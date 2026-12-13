from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agentdiff.sandbox.runner import DockerRunner, LocalRunner

from pydantic import BaseModel, Field

from agentdiff.domain.models import AgentVariant
from agentdiff.events.model import AgentEvent


class AgentDiffError(RuntimeError):
    pass


class AgentNotInstalledError(AgentDiffError):
    pass


class UnsupportedCapabilityError(AgentDiffError):
    pass


class AgentTimeoutError(AgentDiffError):
    pass


class AgentExecutionError(AgentDiffError):
    def __init__(self, message: str, exit_code: int | None = None):
        super().__init__(message)
        self.exit_code = exit_code


@dataclass
class RunContext:
    run_id: str
    workspace: Path
    prompt: str
    timeout_seconds: int = 600
    project_root: Path | None = None
    env_extra: dict[str, str] = field(default_factory=dict)
    runner: LocalRunner | DockerRunner | None = None


@dataclass
class PreparedAgent:
    variant: AgentVariant
    command: list[str] | None = None
    exit_code: int | None = None
    stdout_tail: str = ""
    duration_seconds: float = 0.0
    timed_out: bool = False


@dataclass
class AgentExecutionResult:
    exit_code: int
    duration_seconds: float
    stdout_tail: str = ""
    timed_out: bool = False


class AgentInstallation(BaseModel):
    agent: str
    installed: bool
    version: str | None = None
    binary: str | None = None


class AgentCapabilities(BaseModel):
    agent: str
    supports_model: bool = False
    supports_reasoning: bool = False
    supports_skills: bool = False
    supports_mcp: bool = False
    supports_structured_output: bool = False
    token_usage_available: bool = False
    cost_reporting: bool = False
    supports_cancel: bool = False
    auth_methods: list[str] = Field(default_factory=list)
    notes: str = ""


def validate_variant_capabilities(variant: AgentVariant, caps: AgentCapabilities) -> None:
    if variant.skills and not caps.supports_skills:
        raise UnsupportedCapabilityError(
            f"agent {caps.agent!r} does not support skills in this adapter"
        )
    if variant.mcp_servers and not caps.supports_mcp:
        raise UnsupportedCapabilityError(
            f"agent {caps.agent!r} does not support MCP servers in this adapter"
        )
    if variant.model and not caps.supports_model:
        raise UnsupportedCapabilityError(
            f"agent {caps.agent!r}: setting a model is not supported by this adapter"
        )
    if variant.reasoning_effort and not caps.supports_reasoning:
        raise UnsupportedCapabilityError(
            f"agent {caps.agent!r} does not support reasoning settings in this adapter"
        )


_TOKEN_KEYS = {
    "input_tokens",
    "output_tokens",
    "cached_input_tokens",
    "cache_creation_tokens",
    "reasoning_tokens",
    "input",
    "output",
    "cached",
    "reasoning",
}


def _find_usage(obj) -> dict | None:
    """Tolerant recursive search for a token-usage shaped dict in provider JSON."""
    if isinstance(obj, dict):
        keys = set(obj)
        if (
            keys & _TOKEN_KEYS
            and "tokens" not in obj
            and any(isinstance(obj.get(k), (int, float)) for k in keys & _TOKEN_KEYS)
        ):
            return obj
        if "tokens" in obj and isinstance(obj["tokens"], dict):
            return obj["tokens"]
        for v in obj.values():
            found = _find_usage(v)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_usage(v)
            if found is not None:
                return found
    return None


def _find_text(obj) -> str | None:
    if isinstance(obj, dict):
        for key in ("text", "content", "message"):
            v = obj.get(key)
            if isinstance(v, str) and v.strip():
                return v
        for key in ("item", "part", "delta", "payload"):
            found = _find_text(obj.get(key))
            if found is not None:
                return found
    return None


def _find_cost(obj) -> float | None:
    """Reported cost sitting next to a tokens dict (OpenCode step_finish part)."""
    if isinstance(obj, dict):
        if "tokens" in obj and isinstance(obj.get("cost"), (int, float)):
            return float(obj["cost"])
        for v in obj.values():
            found = _find_cost(v)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_cost(v)
            if found is not None:
                return found
    return None


def events_from_obj(obj, source: str) -> list[AgentEvent]:
    events: list[AgentEvent] = []
    if not isinstance(obj, dict):
        return [AgentEvent(event_type="raw", source=source, payload={"value": str(obj)[:500]})]
    usage = _find_usage(obj)
    if usage is not None:
        payload: dict[str, Any] = {
            k: int(v) for k, v in usage.items() if k in _TOKEN_KEYS and isinstance(v, (int, float))
        }
        # cache sub-dict shape: {"cache": {"read": N, "write": N}}
        cache = usage.get("cache")
        if isinstance(cache, dict):
            if isinstance(cache.get("read"), (int, float)):
                payload["cached"] = int(cache["read"])
            if isinstance(cache.get("write"), (int, float)):
                payload["cache_creation_tokens"] = int(cache["write"])
        if obj.get("cumulative") is True:
            payload["cumulative"] = True
        reported_cost = _find_cost(obj)
        if reported_cost is not None:
            payload["cost_usd_reported"] = reported_cost
        if payload:
            events.append(AgentEvent(event_type="token_usage", source=source, payload=payload))
    text = _find_text(obj)
    raw_type = str(obj.get("type", ""))
    if "tool" in raw_type.lower() or (
        isinstance(obj.get("item"), dict) and "tool" in str(obj["item"].get("type", "")).lower()
    ):
        events.append(
            AgentEvent(
                event_type="tool_call",
                source=source,
                payload={
                    "tool_name": str(obj.get("item", {}).get("name", obj.get("name", "tool")))
                },
            )
        )
    elif text:
        events.append(AgentEvent(event_type="agent_message", source=source, payload={"text": text}))
    if not events:
        events.append(AgentEvent(event_type="raw", source=source, payload={"type": raw_type}))
    return events


class BaseCliAdapter:
    """Shared subprocess plumbing. Adapters must never invent unverified flags."""

    name = "base"
    binary: str | None = None
    version_args: tuple[str, ...] = ("--version",)

    def detect(self) -> AgentInstallation:
        if not self.binary or shutil.which(self.binary) is None:
            return AgentInstallation(
                agent=self.name, installed=False, version=None, binary=self.binary
            )
        version = None
        try:
            proc = subprocess.run(
                [self.binary, *self.version_args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            out = (proc.stdout or proc.stderr or "").strip()
            version = out.splitlines()[0][:120] if out else None
        except Exception:
            version = None
        return AgentInstallation(
            agent=self.name, installed=True, version=version, binary=self.binary
        )

    def capabilities(self) -> AgentCapabilities:
        return AgentCapabilities(agent=self.name)

    def prepare(self, context: RunContext, variant: AgentVariant) -> PreparedAgent:
        return PreparedAgent(variant=variant)

    def build_command(self, context: RunContext, prepared: PreparedAgent) -> list[str]:
        raise NotImplementedError

    def parse_line(self, line: str) -> list[AgentEvent]:
        import json

        stripped = line.strip()
        if not stripped:
            return []
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            return [
                AgentEvent(event_type="agent_message", source=self.name, payload={"text": stripped})
            ]
        return events_from_obj(obj, self.name)

    def execute(self, context: RunContext, prepared: PreparedAgent) -> Iterator[AgentEvent]:
        cmd = prepared.command or self.build_command(context, prepared)
        prepared.command = cmd
        binary = cmd[0]
        from agentdiff.sandbox.runner import LocalRunner

        if context.runner is None and shutil.which(binary) is None and not Path(binary).exists():
            raise AgentNotInstalledError(f"agent binary not found: {binary}")
        import queue
        import threading

        runner = context.runner or LocalRunner()
        env_for_runner = context.env_extra if getattr(runner, "name", "") == "local" else {}
        started = time.time()
        proc = runner.spawn(cmd, context.workspace, env_for_runner)
        lines_q: queue.Queue[str | None] = queue.Queue()

        def reader() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                lines_q.put(line)
            lines_q.put(None)

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        tail: list[str] = []
        timed_out = False
        deadline = started + context.timeout_seconds
        try:
            while True:
                try:
                    line = lines_q.get(timeout=0.1)
                except queue.Empty:
                    if time.time() > deadline:
                        timed_out = True
                        proc.kill()
                        break
                    if proc.poll() is not None and lines_q.empty():
                        break
                    continue
                if line is None:
                    break
                tail.append(line)
                if len(tail) > 200:
                    tail = tail[-200:]
                yield from self.parse_line(line)
                if time.time() > deadline:
                    timed_out = True
                    proc.kill()
                    break
        finally:
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        prepared.duration_seconds = round(time.time() - started, 3)
        prepared.exit_code = proc.returncode
        prepared.timed_out = timed_out or (
            context.timeout_seconds > 0
            and prepared.duration_seconds >= context.timeout_seconds
            and proc.returncode == -9
        )
        prepared.stdout_tail = "".join(tail)[-8000:]
        if prepared.timed_out:
            yield AgentEvent(
                event_type="timeout",
                source=self.name,
                payload={"timeout_seconds": context.timeout_seconds},
            )
            raise AgentTimeoutError(
                f"agent {self.name} exceeded timeout of {context.timeout_seconds}s"
            )

    async def cancel(self, run_id: str) -> None:
        return None

    def finalize(self, context: RunContext, prepared: PreparedAgent) -> AgentExecutionResult:
        if prepared.timed_out:
            raise AgentTimeoutError(f"agent {self.name} timed out")
        code = prepared.exit_code if prepared.exit_code is not None else 1
        result = AgentExecutionResult(
            exit_code=code,
            duration_seconds=prepared.duration_seconds,
            stdout_tail=prepared.stdout_tail,
            timed_out=False,
        )
        if code != 0:
            raise AgentExecutionError(
                f"agent {self.name} exited with code {code}: {prepared.stdout_tail[-500:]}",
                exit_code=code,
            )
        return result


_REGISTRY: dict[str, type] = {}


def register_adapter(name: str, cls: type) -> None:
    _REGISTRY[name] = cls


def _load_entry_points() -> None:
    try:
        from importlib.metadata import entry_points
    except Exception:
        return
    try:
        eps = entry_points(group="agentdiff.agents")
    except Exception:
        return
    for ep in eps:
        try:
            _REGISTRY.setdefault(ep.name, ep.load())
        except Exception:
            continue


def get_adapter(name: str):
    if not _REGISTRY:
        from agentdiff.agents.claude import ClaudeCodeAdapter
        from agentdiff.agents.codex import CodexAdapter
        from agentdiff.agents.fake import FakeAgentAdapter
        from agentdiff.agents.generic import GenericCliAdapter
        from agentdiff.agents.opencode import OpenCodeAdapter

        register_adapter("fake", FakeAgentAdapter)
        register_adapter("opencode", OpenCodeAdapter)
        register_adapter("codex", CodexAdapter)
        register_adapter("claude-code", ClaudeCodeAdapter)
        register_adapter("claude", ClaudeCodeAdapter)
        register_adapter("generic", GenericCliAdapter)
        _load_entry_points()
    key = name.strip().lower()
    if key not in _REGISTRY:
        known = ", ".join(sorted(_REGISTRY))
        raise ValueError(f"unknown agent adapter {name!r}; known adapters: {known}")
    return _REGISTRY[key]()

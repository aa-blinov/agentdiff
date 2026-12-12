from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path

from agentdiff.agents.base import (
    AgentCapabilities,
    AgentExecutionError,
    AgentExecutionResult,
    AgentTimeoutError,
    PreparedAgent,
    RunContext,
)
from agentdiff.events.model import AgentEvent


class FakeAgentAdapter:
    """Deterministic test/demo adapter. Never a hidden stand-in for a real agent:
    it is only selected explicitly via agent: fake."""

    name = "fake"
    binary = None

    def detect(self):
        from agentdiff.agents.base import AgentInstallation

        return AgentInstallation(agent="fake", installed=True, version="fake-1.0", binary=None)

    def capabilities(self) -> AgentCapabilities:
        return AgentCapabilities(
            agent="fake",
            supports_model=True,
            supports_skills=True,
            supports_structured_output=True,
            token_usage_available=True,
            supports_cancel=True,
            auth_methods=["none"],
            notes="Deterministic test adapter; applies variant.extra.patch_files verbatim.",
        )

    def prepare(self, context: RunContext, variant) -> PreparedAgent:
        return PreparedAgent(variant=variant)

    def _write_patch(self, workspace: Path, files: dict) -> None:
        base = workspace.resolve()
        for rel, content in files.items():
            dest = (base / rel).resolve()
            if dest != base and base not in dest.parents:
                raise ValueError(f"patch file {rel} is outside workspace {base}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(str(content), encoding="utf-8")

    def execute(self, context: RunContext, prepared: PreparedAgent) -> Iterator[AgentEvent]:
        extra = prepared.variant.extra or {}
        scenario = str(extra.get("scenario", "success"))
        started = time.time()
        yield AgentEvent(
            event_type="agent_message",
            source="fake",
            payload={"text": f"fake agent scenario={scenario}"},
        )
        if scenario == "timeout":
            delay = float(extra.get("delay_seconds", context.timeout_seconds + 5))
            if delay > context.timeout_seconds:
                time.sleep(min(delay, context.timeout_seconds + 0.1))
                prepared.timed_out = True
                prepared.duration_seconds = round(time.time() - started, 3)
                yield AgentEvent(
                    event_type="timeout",
                    source="fake",
                    payload={"timeout_seconds": context.timeout_seconds},
                )
                raise AgentTimeoutError("fake agent timed out")
            time.sleep(delay)

        patch_files: dict = extra.get("patch_files", {}) or {}
        if scenario == "partial" and patch_files:
            first = next(iter(patch_files.items()))
            self._write_patch(context.workspace, {first[0]: first[1]})
            prepared.exit_code = 1
            raise AgentExecutionError("fake agent crashed mid-write (partial result)")
        if patch_files:
            self._write_patch(context.workspace, patch_files)
            for rel in patch_files:
                yield AgentEvent(
                    event_type="file_changed", source="fake", payload={"path": str(rel)}
                )

        if scenario == "excessive":
            yield AgentEvent(
                event_type="agent_message",
                source="fake",
                payload={"text": "x" * 20000},
            )
        if scenario == "crash":
            prepared.exit_code = 1
            raise AgentExecutionError("fake agent crashed")

        tokens = extra.get("tokens", {"input": 120, "output": 30}) or {}
        if scenario == "cumulative":
            for inp, out in ((100, 10), (100, 10), (300, 60)):
                yield AgentEvent(
                    event_type="token_usage",
                    source="fake",
                    payload={"input": inp, "output": out, "cumulative": True},
                )
        elif scenario == "missing_tokens":
            pass
        else:
            yield AgentEvent(
                event_type="token_usage",
                source="fake",
                payload={
                    "input": int(tokens.get("input", 0)),
                    "output": int(tokens.get("output", 0)),
                },
            )
        prepared.exit_code = int(extra.get("exit_code", 0))
        prepared.duration_seconds = round(time.time() - started, 3)
        if prepared.exit_code != 0:
            raise AgentExecutionError(
                f"fake agent exited with code {prepared.exit_code}",
                exit_code=prepared.exit_code,
            )

    def finalize(self, context: RunContext, prepared: PreparedAgent) -> AgentExecutionResult:
        if prepared.timed_out:
            raise AgentTimeoutError("fake agent timed out")
        code = prepared.exit_code if prepared.exit_code is not None else 0
        if code != 0:
            raise AgentExecutionError(f"fake agent exited with code {code}", exit_code=code)
        return AgentExecutionResult(exit_code=0, duration_seconds=prepared.duration_seconds or 0.0)

    async def cancel(self, run_id: str) -> None:
        return None

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from agentdiff.agents.base import get_adapter
from agentdiff.config.schema import ConfigError, load_config
from agentdiff.sandbox.docker import docker_available
from agentdiff.security.redact import redact


def _git_version() -> str | None:
    if shutil.which("git") is None:
        return None
    try:
        proc = subprocess.run(
            ["git", "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        return (proc.stdout or "").strip().splitlines()[0] if proc.stdout else None
    except Exception:
        return None


def find_git_root(start: Path) -> Path:
    start = Path(start)
    try:
        proc = subprocess.run(
            ["git", "-C", str(start), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return Path(proc.stdout.strip())
    except Exception:
        pass
    return start


def default_config_path(source: Path) -> Path:
    for candidate in (source / ".agentdiff" / "benchmark.yaml", source / "benchmark.yaml"):
        if candidate.exists():
            return candidate
    return source / ".agentdiff" / "benchmark.yaml"


def collect_doctor_report(source: Path, config_path: Path | None = None) -> dict:
    source = Path(source)
    agents = []
    for name in ("fake", "opencode", "codex", "claude-code"):
        try:
            adapter = get_adapter(name)
            det = adapter.detect()
            caps = adapter.capabilities()
            agents.append(
                {
                    "agent": name,
                    "installed": bool(det.installed),
                    "version": det.version,
                    "binary": det.binary,
                    "capabilities": caps.model_dump() if hasattr(caps, "model_dump") else {},
                }
            )
        except Exception as exc:
            agents.append(
                {
                    "agent": name,
                    "installed": False,
                    "version": None,
                    "binary": None,
                    "error": redact(str(exc)),
                }
            )
    cfg_path = Path(config_path) if config_path else default_config_path(source)
    config_info: dict = {
        "path": str(cfg_path),
        "exists": cfg_path.exists(),
        "valid": False,
        "error": None,
    }
    if cfg_path.exists():
        try:
            load_config(cfg_path)
            config_info["valid"] = True
        except ConfigError as exc:
            config_info["error"] = redact(str(exc))
        except Exception as exc:
            config_info["error"] = redact(str(exc))
    git_version = _git_version()
    return {
        "git": {"available": git_version is not None, "version": git_version},
        "docker": {"available": docker_available()},
        "agents": agents,
        "config": config_info,
        "source_root": str(source),
        "python": __import__("sys").version.split()[0],
    }

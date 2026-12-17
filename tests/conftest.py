"""Unit-test Docker runner double.

Production code only ever builds a real DockerRunner. Unit tests that exercise
orchestrator/agent/evaluation wiring (not container execution itself) patch
``build_runner`` with this double, which mirrors the DockerRunner contract:
environment is accepted only at construction, a provisioned profile dir
becomes HOME/USERPROFILE, and commands run in the workspace. Real container
behaviour is covered by tests/integration/test_docker_sandbox.py.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from agentdiff.sandbox.runner import RunResult

_MINIMAL_ENV_KEYS = (
    "PATH",
    "Path",
    "SystemRoot",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "TMPDIR",
    "LANG",
    "LC_ALL",
    "PATHEXT",
)


class HostDockerRunnerDouble:
    """DockerRunner-shaped double that executes on the test host."""

    name = "docker"

    def __init__(
        self,
        workspace: Path | None = None,
        env: dict[str, str] | None = None,
        profile_dir: Path | None = None,
        home: str = "/home/node",
        image: str | None = None,
        **_ignored,
    ) -> None:
        self.workspace = Path(workspace) if workspace else None
        self.env = dict(env or {})
        self.profile_dir = Path(profile_dir) if profile_dir else None
        self.home = home
        self.image = image

    def _effective_env(self) -> dict[str, str]:
        env = {k: os.environ[k] for k in _MINIMAL_ENV_KEYS if k in os.environ}
        env.update(self.env)
        if self.profile_dir is not None:
            # Mirror DockerRunner.docker_args: the provisioned profile mount
            # sets HOME after the variant env allowlist.
            env["HOME"] = str(self.profile_dir)
            env["USERPROFILE"] = str(self.profile_dir)
        return env

    def spawn(self, cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen:
        if env:
            raise ValueError("docker double accepts environment only at construction")
        return subprocess.Popen(
            cmd,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=self._effective_env(),
        )

    def run_shell(
        self,
        command: str,
        cwd: Path,
        timeout: int,
        env: dict[str, str] | None = None,
    ) -> RunResult:
        if env:
            raise ValueError("docker double accepts environment only at construction")
        try:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=str(cwd),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=self._effective_env(),
            )
            return RunResult(proc.returncode, (proc.stdout or "") + (proc.stderr or ""))
        except subprocess.TimeoutExpired as exc:
            out = ""
            for stream in (exc.stdout, exc.stderr):
                if stream:
                    out += stream.decode(errors="replace") if isinstance(stream, bytes) else stream
            return RunResult(-1, out + f"\ntimeout after {timeout}s", timed_out=True)


@pytest.fixture
def host_runner():
    return HostDockerRunnerDouble()


@pytest.fixture
def make_host_runner():
    return HostDockerRunnerDouble


@pytest.fixture(autouse=True)
def _docker_double_for_unit_tests(request, monkeypatch):
    """Patch build_runner for unit tests; integration/e2e keep the real DockerRunner."""
    path = str(getattr(request.node, "path", ""))
    parts = Path(path).parts
    if "integration" in parts or "e2e" in parts:
        yield
        return

    def fake_build(cfg, workspace, variant, profile_dir=None):
        return HostDockerRunnerDouble(
            workspace=workspace,
            env=dict(variant.env or {}),
            profile_dir=profile_dir,
            home=cfg.sandbox.home,
            image=cfg.sandbox.image,
        )

    monkeypatch.setattr("agentdiff.orchestrator.engine.build_runner", fake_build)
    yield

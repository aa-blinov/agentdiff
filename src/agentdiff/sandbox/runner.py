from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from agentdiff.security.redact import redact

# Some Windows setups expose a docker CLI that loses container stdout when the
# daemon runs inside WSL. Point this at a working client, e.g. "wsl -e docker".
DOCKER_CLI_ENV = "AGENTDIFF_DOCKER_CLI"


def resolve_docker_cli() -> list[str]:
    raw = os.environ.get(DOCKER_CLI_ENV, "").strip()
    if raw:
        return shlex.split(raw)
    return ["docker"]


def _is_wsl_cli(cli: list[str]) -> bool:
    head = Path(cli[0]).name.lower()
    return head in ("wsl", "wsl.exe")


def to_engine_path(path: Path, cli: list[str] | None = None) -> str:
    """Translate a Windows path for a WSL-hosted engine (C:\\x -> /mnt/c/x)."""
    cli = cli or resolve_docker_cli()
    raw = str(path)
    if _is_wsl_cli(cli):
        # Handle the drive form before touching the filesystem: resolving
        # "C:/x" on Linux would prepend the current directory.
        match = re.match(r"^([A-Za-z]):[\\/](.*)$", raw)
        if match:
            rest = match.group(2).replace("\\", "/")
            return f"/mnt/{match.group(1).lower()}/{rest}"
    resolved = Path(raw).resolve()
    if _is_wsl_cli(cli) and re.match(r"^[A-Za-z]:", str(resolved)):
        drive = resolved.drive.rstrip(":").lower()
        rest = str(resolved)[2:].replace("\\", "/")
        return f"/mnt/{drive}{rest}"
    return str(resolved)


def host_user() -> str:
    """Run containers as the workspace owner so bind-mounted writes succeed."""
    getuid = getattr(os, "getuid", None)
    getgid = getattr(os, "getgid", None)
    if getuid is not None and getgid is not None:
        return f"{getuid()}:{getgid()}"
    return "1000:1000"


NETWORK_MODES = {"disabled": "none", "unrestricted": "bridge", "restricted": "internal"}
INTERNAL_NETWORK = "agentdiff-restricted"


class SandboxError(RuntimeError):
    pass


@dataclass
class RunResult:
    returncode: int
    output: str
    timed_out: bool = False


class LocalRunner:
    """Runs commands on the host. Not a security boundary."""

    name = "local"

    def spawn(self, cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen:
        return subprocess.Popen(
            cmd,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env={**os.environ, **env},
        )

    def run_shell(
        self,
        command: str,
        cwd: Path,
        timeout: int,
        env: dict[str, str] | None = None,
    ) -> RunResult:
        merged = {**os.environ, **(env or {})}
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
                env=merged,
            )
            return RunResult(proc.returncode, (proc.stdout or "") + (proc.stderr or ""))
        except subprocess.TimeoutExpired as exc:
            out = ""
            for stream in (exc.stdout, exc.stderr):
                if stream:
                    out += stream.decode(errors="replace") if isinstance(stream, bytes) else stream
            return RunResult(-1, out + f"\ntimeout after {timeout}s", timed_out=True)


class DockerRunner:
    """Executes the agent and the checks inside a throwaway container.

    Hardening applied to every run: no privileged mode, no docker socket, all
    capabilities dropped, no-new-privileges, non-root user, PID/memory/CPU limits,
    only the workspace bind-mounted, and only explicitly configured environment
    variables passed through. The image must already contain the agent CLI.
    """

    name = "docker"

    def __init__(
        self,
        image: str,
        workspace: Path,
        network_mode: str = "disabled",
        cpus: float | None = None,
        memory: str | None = None,
        env: dict[str, str] | None = None,
        user: str | None = None,
        pids_limit: int = 512,
        cli: list[str] | None = None,
        profile_dir: Path | None = None,
        home: str = "/home/node",
    ) -> None:
        if not image:
            raise SandboxError("docker sandbox requires sandbox.image")
        self.image = image
        # Keep the raw path: to_engine_path resolves it, and it must see a
        # drive-letter path before any filesystem access.
        self.workspace = Path(workspace)
        self.network_mode = network_mode
        self.cpus = cpus
        self.memory = memory
        self.env = dict(env or {})
        self.user = user or host_user()
        self.pids_limit = pids_limit
        self.cli = list(cli) if cli else resolve_docker_cli()
        # Optional per-run profile directory bind-mounted at `home`: a clean,
        # orchestrator-provisioned HOME (skills/configs/auth files) that is
        # destroyed with the run. Nothing from the host home leaks in.
        self.profile_dir = Path(profile_dir) if profile_dir else None
        self.home = home

    def _docker(self, *args: str) -> list[str]:
        return [*self.cli, *args]

    def _network(self) -> str:
        mode = NETWORK_MODES.get(self.network_mode)
        if mode is None:
            raise SandboxError(
                f"unsupported sandbox.network.mode {self.network_mode!r}; "
                "use disabled, unrestricted or restricted"
            )
        return INTERNAL_NETWORK if self.network_mode == "restricted" else mode

    def ensure_ready(self) -> None:
        """Daemon-side preparation: internal network for 'restricted' runs."""
        if not docker_available():
            raise SandboxError(
                "docker daemon is not available; start Docker or use execution.sandbox: local"
            )
        if self.network_mode == "restricted":
            self.ensure_internal_network()

    def ensure_internal_network(self) -> None:
        inspect = subprocess.run(
            self._docker("network", "inspect", INTERNAL_NETWORK),
            capture_output=True,
            text=True,
        )
        if inspect.returncode == 0:
            return
        create = subprocess.run(
            self._docker("network", "create", "--internal", INTERNAL_NETWORK),
            capture_output=True,
            text=True,
        )
        if create.returncode != 0:
            raise SandboxError(f"cannot create internal network: {redact(create.stderr.strip())}")

    def docker_args(self, cmd: list[str]) -> list[str]:
        args = [
            *self.cli,
            "run",
            "--rm",
            "-i",
            "--network",
            self._network(),
            "--security-opt",
            "no-new-privileges:true",
            "--cap-drop=ALL",
            "--pids-limit",
            str(self.pids_limit),
            "--user",
            self.user,
            "-v",
            f"{to_engine_path(self.workspace, self.cli)}:/workspace",
            "-w",
            "/workspace",
        ]
        if self.memory:
            args += ["--memory", self.memory]
        if self.cpus:
            args += ["--cpus", str(self.cpus)]
        for key, value in self.env.items():
            if not key.replace("_", "").isalnum():
                raise SandboxError(f"invalid environment variable name: {key!r}")
            args += ["-e", f"{key}={value}"]
        if self.profile_dir is not None:
            # Mount only the provisioned top-level entries (.agents, .config,
            # .local, ...), not the whole home: shadowing the image home also
            # shadows the model catalog cache the harness warms at runtime,
            # which made some models unresolvable (verified live).
            args += ["-e", f"HOME={self.home}"]
            profile = Path(self.profile_dir)
            if profile.is_dir():
                for entry in sorted(profile.iterdir(), key=lambda p: p.name):
                    args += [
                        "-v",
                        f"{to_engine_path(entry, self.cli)}:{self.home}/{entry.name}",
                    ]
        args.append(self.image)
        args.extend(cmd)
        return args

    def spawn(self, cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen:
        if env:
            # Values are merged at construction time; passing them per call would
            # bypass the explicit allowlist.
            raise SandboxError("docker runner accepts environment only at construction")
        self.ensure_ready()
        return subprocess.Popen(
            self.docker_args(cmd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

    def run_shell(
        self,
        command: str,
        cwd: Path,
        timeout: int,
        env: dict[str, str] | None = None,
    ) -> RunResult:
        if env:
            raise SandboxError("docker runner accepts environment only at construction")
        self.ensure_ready()
        try:
            proc = subprocess.run(
                self.docker_args(["sh", "-lc", command]),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            return RunResult(proc.returncode, (proc.stdout or "") + (proc.stderr or ""))
        except subprocess.TimeoutExpired as exc:
            out = ""
            for stream in (exc.stdout, exc.stderr):
                if stream:
                    out += stream.decode(errors="replace") if isinstance(stream, bytes) else stream
            return RunResult(-1, out + f"\ntimeout after {timeout}s", timed_out=True)


def docker_available(cli: list[str] | None = None) -> bool:
    cli = cli or resolve_docker_cli()
    if shutil.which(cli[0]) is None and not Path(cli[0]).exists():
        return False
    try:
        proc = subprocess.run(
            [*cli, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except Exception:
        return False
    return proc.returncode == 0


def docker_streams_output(image: str = "alpine:3.20", cli: list[str] | None = None) -> bool:
    """Probe whether this docker client relays container stdout (see DOCKER_CLI_ENV)."""
    cli = cli or resolve_docker_cli()
    try:
        proc = subprocess.run(
            [*cli, "run", "--rm", image, "echo", "stream-probe"],
            capture_output=True,
            text=True,
            timeout=120,
        )
    except Exception:
        return False
    return proc.returncode == 0 and "stream-probe" in (proc.stdout or "")

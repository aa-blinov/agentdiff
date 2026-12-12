from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    proc = subprocess.run(
        ["docker", "info", "--format", "{{.ServerVersion}}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    return proc.returncode == 0


def run_command_in_docker(
    image: str,
    workspace: Path,
    command: str,
    timeout_seconds: int = 600,
    network_mode: str = "disabled",
) -> subprocess.CompletedProcess:
    """Run a trusted config command in a throwaway container with the workspace mounted.

    Hardening: non-root user, no-new-privileges, dropped capabilities, no docker socket,
    memory/cpu limits applied by caller config where set. This is defense-in-depth,
    not a claim of absolute safety against malicious code (TZ §11).
    """
    network = {"disabled": "none", "unrestricted": "bridge"}.get(network_mode)
    if network is None:
        raise ValueError(
            f"network_mode {network_mode!r} is not technically enforced; "
            "refusing to claim restricted networking"
        )
    args = [
        "docker",
        "run",
        "--rm",
        "--network",
        network,
        "--security-opt",
        "no-new-privileges:true",
        "--cap-drop=ALL",
        "--user",
        "1000:1000",
        "--memory",
        "2g",
        "-v",
        f"{Path(workspace).resolve()}:/work",
        "-w",
        "/work",
        image,
        "sh",
        "-c",
        command,
    ]
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
    )

from pathlib import Path

import pytest

from agentdiff.sandbox.runner import DockerRunner, SandboxError


def runner(tmp_path, **kw):
    kw.setdefault("cli", ["docker"])
    return DockerRunner(image="python:3.12-slim", workspace=tmp_path, **kw)


def test_docker_args_carry_hardening(tmp_path):
    args = runner(tmp_path, cpus=2, memory="4g", env={"OPENROUTER_API_KEY": "x"}).docker_args(
        ["opencode", "run", "hi"]
    )
    assert args[:3] == ["docker", "run", "--rm"]
    joined = " ".join(args)
    assert "--security-opt no-new-privileges:true" in joined
    assert "--cap-drop=ALL" in joined
    from agentdiff.sandbox.runner import host_user

    assert f"--user {host_user()}" in joined
    assert "--pids-limit 512" in joined
    assert "--memory 4g" in joined
    assert "--cpus 2" in joined
    assert f"-v {tmp_path.resolve()}:/workspace" in joined
    assert "python:3.12-slim opencode run hi" in joined
    # no docker socket, no privileged mode
    assert "docker.sock" not in joined
    assert "--privileged" not in joined


def test_network_modes_are_technically_mapped(tmp_path):
    assert "none" in runner(tmp_path, network_mode="disabled").docker_args(["true"])
    assert "bridge" in runner(tmp_path, network_mode="unrestricted").docker_args(["true"])
    # restricted uses an internal docker network (enforced, not claimed)
    restricted = runner(tmp_path, network_mode="restricted")
    assert "agentdiff-restricted" in restricted.docker_args(["true"])


def test_unknown_network_mode_rejected(tmp_path):
    with pytest.raises(SandboxError, match="network"):
        runner(tmp_path, network_mode="sort-of-restricted").docker_args(["true"])


def test_empty_image_rejected(tmp_path):
    with pytest.raises(SandboxError, match="image"):
        DockerRunner(image="", workspace=tmp_path)


def test_per_call_env_bypasses_allowlist(tmp_path):
    r = runner(tmp_path, env={"A": "1"})
    with pytest.raises(SandboxError, match="environment"):
        r.spawn(["true"], tmp_path, {"SECRET": "leak"})


def test_invalid_env_name_rejected(tmp_path):
    with pytest.raises(SandboxError, match="environment"):
        runner(tmp_path, env={"BAD KEY": "1"}).docker_args(["true"])


def test_wsl_cli_gets_converted_mount_path(tmp_path):
    from agentdiff.sandbox.runner import to_engine_path

    r = DockerRunner(image="alpine", workspace=Path("C:/work/ws"), cli=["wsl", "-e", "docker"])
    args = r.docker_args(["true"])
    joined = " ".join(args)
    assert "/mnt/c/work/ws:/workspace" in joined
    assert to_engine_path(Path("C:/work/ws"), ["docker"]) == str(Path("C:/work/ws").resolve())


def test_cli_from_environment(monkeypatch):
    from agentdiff.sandbox.runner import resolve_docker_cli

    monkeypatch.setenv("AGENTDIFF_DOCKER_CLI", "wsl -e docker")
    assert resolve_docker_cli() == ["wsl", "-e", "docker"]
    monkeypatch.delenv("AGENTDIFF_DOCKER_CLI")
    assert resolve_docker_cli() == ["docker"]

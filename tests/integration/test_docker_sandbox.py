"""Real Docker execution tests. Skipped when no daemon is reachable.

These prove the documented properties rather than the argv shape: the agent command
runs inside the container, the workspace is shared, the environment is limited to the
configured variables, and the filesystem outside the mount stays untouched.
"""

import asyncio
import json
import subprocess

import pytest

from agentdiff.config.schema import load_config
from agentdiff.orchestrator.engine import run_experiment
from agentdiff.sandbox.runner import (
    DockerRunner,
    docker_available,
    docker_streams_output,
    resolve_docker_cli,
)
from agentdiff.storage.repository import Repository

IMAGE = "alpine:3.20"
CLI = resolve_docker_cli()
AVAILABLE = docker_available(CLI)
STREAMS = docker_streams_output(IMAGE, CLI) if AVAILABLE else False

pytestmark = [
    pytest.mark.skipif(not AVAILABLE, reason="docker daemon is not available"),
    pytest.mark.skipif(
        not STREAMS,
        reason=(
            "this docker client does not relay container stdout; "
            "set AGENTDIFF_DOCKER_CLI, e.g. 'wsl -e docker'"
        ),
    ),
]


@pytest.fixture(scope="module", autouse=True)
def image_present():
    subprocess.run([*CLI, "pull", "-q", IMAGE], capture_output=True, text=True, timeout=300)


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


def test_container_runs_in_workspace_and_cannot_see_host_outside_mount(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "seed.txt").write_text("from host")
    secret = tmp_path / "outside.txt"
    secret.write_text("host only")

    runner = DockerRunner(IMAGE, ws, network_mode="disabled", cli=CLI)
    result = runner.run_shell(
        "cat seed.txt > inside.txt && ls /workspace && (cat /workspace/../outside.txt || true)",
        ws,
        60,
    )
    assert result.returncode == 0, result.output
    assert (ws / "inside.txt").read_text().strip() == "from host"
    # the workspace is the only mount; sibling host files are not visible
    assert "host only" not in result.output


def test_environment_is_limited_to_configured_variables(tmp_path):
    runner = DockerRunner(IMAGE, tmp_path, env={"ALLOWED": "yes"}, cli=CLI)
    result = runner.run_shell(
        'echo "allowed=$ALLOWED user=$(id -u) key=[${OPENROUTER_API_KEY:-}]"',
        tmp_path,
        60,
    )
    import os

    expected_uid = os.getuid() if hasattr(os, "getuid") else 1000
    assert result.returncode == 0, result.output
    assert "allowed=yes" in result.output
    assert f"user={expected_uid}" in result.output
    # the host environment is not forwarded: only the configured variable exists
    assert "key=[]" in result.output


def test_profile_dir_is_mounted_as_home_with_provisioned_skill(tmp_path):
    profile = tmp_path / "agentdiff-profile"
    skill_dir = profile / ".agents" / "skills" / "caveman"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("# caveman\n", encoding="utf-8")
    ws = tmp_path / "ws"
    ws.mkdir()

    runner = DockerRunner(
        IMAGE,
        ws,
        network_mode="disabled",
        cli=CLI,
        profile_dir=profile,
        home="/home/agent",
    )
    result = runner.run_shell(
        "test -f $HOME/.agents/skills/caveman/SKILL.md && echo provisioned-ok "
        "&& echo home=$HOME && (test -f /root/.agents/skills/caveman/SKILL.md && echo root-leak || echo no-root-skill)",
        ws,
        60,
    )
    assert result.returncode == 0, result.output
    assert "provisioned-ok" in result.output
    assert "home=/home/agent" in result.output
    assert "no-root-skill" in result.output
    # the container's writes into the provisioned home land in our profile dir
    runner.run_shell("echo hi > $HOME/.agents/skills/caveman/wrote.txt", ws, 60)
    assert (skill_dir / "wrote.txt").read_text(encoding="utf-8").strip() == "hi"


def test_network_disabled_blocks_outbound(tmp_path):
    runner = DockerRunner(IMAGE, tmp_path, network_mode="disabled", cli=CLI)
    result = runner.run_shell("wget -q -T 5 -O- http://example.com", tmp_path, 30)
    assert result.returncode != 0


async def test_full_experiment_runs_inside_docker(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("docker task\n")
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@t.t")
    git(repo, "config", "user.name", "T")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")

    script = "printf 'container-wrote-this' > result.txt"
    cfg_path = tmp_path / "benchmark.yaml"
    cfg_path.write_text(
        f"""version: 1
benchmark:
  name: docker-e2e
execution:
  sandbox: docker
  timeout_seconds: 120
sandbox:
  image: {IMAGE}
  memory: 512m
  cpus: 1
  network:
    mode: disabled
variants:
  only:
    agent: generic
    extra:
      command: {json.dumps(["sh", "-c", script])}
tasks:
  - id: write-file
    title: Write a file inside the container
    prompt: write result.txt
    verification:
      - id: check
        command: test "$(cat result.txt)" = container-wrote-this
        required: true
""",
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    result = await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff")
    store = Repository(tmp_path / ".agentdiff" / "state.db")
    run = store.get_runs(result["experiment_id"])[0]
    assert run["status"] == "succeeded", run.get("error_message")
    # the diff captured on the host proves the container wrote into the mount
    patch = (
        tmp_path
        / ".agentdiff"
        / "experiments"
        / result["experiment_id"]
        / "runs"
        / run["id"]
        / "changes.patch"
    ).read_text(encoding="utf-8")
    assert "result.txt" in patch


def _run(coro):
    return asyncio.run(coro)

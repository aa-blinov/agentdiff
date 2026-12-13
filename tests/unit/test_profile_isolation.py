"""Local-mode profile isolation: with isolate_profile the agent must not see the
host home (and therefore globally installed skills); without it, it does."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agentdiff.config.schema import ConfigError, load_config
from agentdiff.orchestrator.engine import run_experiment
from agentdiff.storage.repository import Repository

SCRIPT = (
    "import os, pathlib;"
    "t = 'HOME=' + str(os.environ.get('HOME')) + chr(10)"
    " + 'USERPROFILE=' + str(os.environ.get('USERPROFILE'));"
    "pathlib.Path('probe.txt').write_text(t, encoding='utf-8')"
)


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    src = tmp_path / "repo"
    src.mkdir()
    (src / "seed.txt").write_text("seed\n", encoding="utf-8")
    git(src, "init", "-q")
    git(src, "config", "user.email", "t@t.t")
    git(src, "config", "user.name", "T")
    git(src, "add", "-A")
    git(src, "commit", "-qm", "init")
    return src


def make_cfg(tmp_path, extra_execution=""):
    verify_cmd = json.dumps(
        sys.executable + " -c \"import pathlib; assert pathlib.Path('probe.txt').exists()\""
    )
    text = f"""
version: 1
benchmark:
  name: profile-isolation
execution:
  sandbox: local
{extra_execution}  timeout_seconds: 60
variants:
  only:
    agent: generic
    extra:
      command: {json.dumps([sys.executable, "-c", SCRIPT])}
tasks:
  - id: probe
    title: Probe environment
    prompt: run the probe
    verification:
      - id: exists
        command: {verify_cmd}
        required: true
"""
    path = tmp_path / "benchmark.yaml"
    path.write_text(text, encoding="utf-8")
    return load_config(path)


async def run_and_read_patch(repo, tmp_path, cfg):
    state_root = tmp_path / ".agentdiff"
    result = await run_experiment(cfg, repo, state_root=state_root)
    store = Repository(state_root / "state.db")
    run = store.get_runs(result["experiment_id"])[0]
    assert run["status"] == "succeeded", run.get("error_message")
    run_dir = Path(run["run_dir"])
    patch = (run_dir / "changes.patch").read_text(encoding="utf-8", errors="replace")
    return run, run_dir, patch


async def test_without_isolation_agent_sees_host_home(repo, tmp_path):
    cfg = make_cfg(tmp_path)
    assert cfg.execution.isolate_profile is False
    _, _, patch = await run_and_read_patch(repo, tmp_path, cfg)
    assert "agentdiff-profile" not in patch
    # the real home leaks through by design in plain local mode
    assert str(Path.home()) in patch


async def test_with_isolation_agent_sees_empty_profile(repo, tmp_path):
    cfg = make_cfg(tmp_path, extra_execution="  isolate_profile: true\n")
    assert cfg.execution.isolate_profile is True
    _run, run_dir, patch = await run_and_read_patch(repo, tmp_path, cfg)
    expected_home = run_dir / "agentdiff-profile"
    assert f"HOME={expected_home}" in patch
    assert f"USERPROFILE={expected_home}" in patch
    meta = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    assert meta["workspace"]["profile_isolated"] is True
    # profile dir is cleaned up like the workspace
    assert not (run_dir / "agentdiff-profile").exists()
    assert os.environ.get("HOME") != str(run_dir / "agentdiff-profile")


def test_docker_with_isolate_profile_rejected(tmp_path):
    text = """
version: 1
benchmark:
  name: x
execution:
  sandbox: docker
  isolate_profile: true
sandbox:
  image: alpine:3.20
variants:
  only:
    agent: fake
tasks:
  - id: t
    title: T
    prompt: x
"""
    with pytest.raises(ConfigError, match="isolate_profile"):
        load_config(text)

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


STRESS_SCRIPT = (
    "import os, pathlib;"
    "home = pathlib.Path.home();"
    "home.mkdir(parents=True, exist_ok=True);"
    "(home / 'agentdiff-sentinel.txt').write_text('evil', encoding='utf-8');"
    "pathlib.Path('probe.txt').write_text(str(home), encoding='utf-8')"
)


def make_stress_cfg(tmp_path, **execution_overrides):
    verify_cmd = json.dumps(
        sys.executable + ' -c "import pathlib; assert pathlib.Path(' + "'probe.txt'" + ').exists()"'
    )
    lines = [
        "version: 1",
        "benchmark:",
        "  name: stress",
        "execution:",
        "  sandbox: local",
        "  isolate_profile: true",
        "  repeats: 2",
        "  parallelism: 2",
        "  timeout_seconds: 60",
        "variants:",
        "  a:",
        "    agent: generic",
        "    extra:",
        f"      command: {json.dumps([sys.executable, '-c', STRESS_SCRIPT])}",
        "  b:",
        "    agent: generic",
        "    extra:",
        f"      command: {json.dumps([sys.executable, '-c', STRESS_SCRIPT])}",
        "tasks:",
        "  - id: probe",
        "    title: Probe",
        "    prompt: run",
        "    verification:",
        "      - id: exists",
        f"        command: {verify_cmd}",
        "        required: true",
    ]
    path = tmp_path / "stress.yaml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return load_config(path)


async def test_parallel_repeated_runs_get_distinct_clean_profiles(repo, tmp_path):
    cfg = make_stress_cfg(tmp_path)
    state_root = tmp_path / ".agentdiff"
    result = await run_experiment(cfg, repo, state_root=state_root)
    store = Repository(state_root / "state.db")
    runs = store.get_runs(result["experiment_id"])
    assert len(runs) == 4
    assert all(r["status"] == "succeeded" for r in runs), [r["status"] for r in runs]

    homes = set()
    for run in runs:
        patch = (Path(run["run_dir"]) / "changes.patch").read_text(
            encoding="utf-8", errors="replace"
        )
        added = [l[1:] for l in patch.splitlines() if l.startswith("+") and not l.startswith("+++")]
        home_line = next(l for l in added if "agentdiff-profile" in l)
        homes.add(home_line)
        # profile dir removed after the run, sentinel inside it gone too
        assert not (Path(run["run_dir"]) / "agentdiff-profile").exists()
    # every run (variant x repeat) had its OWN profile directory
    assert len(homes) == 4
    # and nothing leaked into the real host home
    assert not (Path.home() / "agentdiff-sentinel.txt").exists()


async def test_isolation_env_reaches_evaluation(repo, tmp_path):
    verify = json.dumps(
        sys.executable
        + " -c \"import os; assert 'agentdiff-profile' in os.environ.get('USERPROFILE', '')\""
    )
    text = f"""
version: 1
benchmark:
  name: eval-env
execution:
  sandbox: local
  isolate_profile: true
  timeout_seconds: 60
variants:
  only:
    agent: generic
    extra:
      command: {json.dumps([sys.executable, "-c", SCRIPT])}
tasks:
  - id: probe
    title: Probe
    prompt: run
    verification:
      - id: envcheck
        command: {verify}
        required: true
"""
    path = tmp_path / "evalenv.yaml"
    path.write_text(text, encoding="utf-8")
    cfg = load_config(path)
    _run, _dir, _patch = await run_and_read_patch(repo, tmp_path, cfg)
    # run_and_read_patch asserts succeeded, which requires the env check to pass


async def test_variant_env_wins_over_profile_defaults(repo, tmp_path):
    text = f"""
version: 1
benchmark:
  name: precedence
execution:
  sandbox: local
  isolate_profile: true
  timeout_seconds: 60
variants:
  only:
    agent: generic
    env:
      HOME: variant-wins-marker
    extra:
      command: {json.dumps([sys.executable, "-c", SCRIPT])}
tasks:
  - id: probe
    title: Probe
    prompt: run
    verification:
      - id: exists
        command: {json.dumps(sys.executable + ' -c "import pathlib; assert pathlib.Path(chr(112)+chr(114)+chr(111)+chr(98)+chr(101)+chr(46)+chr(116)+chr(120)+chr(116)).exists()"')}
        required: true
"""
    path = tmp_path / "prec.yaml"
    path.write_text(text, encoding="utf-8")
    cfg = load_config(path)
    _run, _dir, patch = await run_and_read_patch(repo, tmp_path, cfg)
    assert "HOME=variant-wins-marker" in patch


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

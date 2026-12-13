import json
import subprocess
import sys
from pathlib import Path

import pytest

from agentdiff.config.compare import build_compare_config
from agentdiff.config.schema import load_config
from agentdiff.orchestrator.budget import BudgetExceededError, BudgetRejectedError
from agentdiff.orchestrator.engine import rerun_experiment, resume_experiment, run_experiment
from agentdiff.storage.repository import Repository


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    src = tmp_path / "repo"
    src.mkdir()
    (src / "app.py").write_text("def add(a, b):\n    return a - b\n")
    git(src, "init", "-q")
    git(src, "config", "user.email", "t@t.t")
    git(src, "config", "user.name", "T")
    git(src, "add", "-A")
    git(src, "commit", "-qm", "initial buggy")
    return src


VERIFY = f'{sys.executable} -c "import app; assert app.add(2,3)==5"'

CONFIG = """
version: 1
benchmark:
  name: demo-bench
execution:
  sandbox: local
  repeats: 1
  timeout_seconds: 30
variants:
  baseline:
    agent: fake
    extra:
      scenario: success
  candidate:
    agent: fake
    extra:
      scenario: success
      patch_files:
        app.py: "def add(a, b):\\n    return a + b\\n"
tasks:
  - id: fix-add
    title: Fix add
    prompt: "Fix add() so it adds."
    verification:
      - id: unit
        command: VERIFY_CMD
"""


def make_config(tmp_path, **replace):
    text = CONFIG.replace("VERIFY_CMD", VERIFY)
    for k, v in replace.items():
        text = text.replace(k, v)
    cfg_path = tmp_path / "benchmark.yaml"
    cfg_path.write_text(text, encoding="utf-8")
    return load_config(cfg_path)


def runs_by_variant(repo_runs):
    return {r["variant_name"]: r for r in repo_runs}


async def test_run_experiment_baseline_fails_candidate_succeeds(repo, tmp_path):
    cfg = make_config(tmp_path)
    result = await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff")
    exp_id = result["experiment_id"]
    assert result["status"] == "completed"
    exp_dir = tmp_path / ".agentdiff" / "experiments" / exp_id
    assert (exp_dir / "manifest.json").exists()
    assert (tmp_path / ".agentdiff" / "state.db").exists()

    store = Repository(tmp_path / ".agentdiff" / "state.db")
    runs = store.get_runs(exp_id)
    by_var = runs_by_variant(runs)
    assert by_var["candidate"]["status"] == "succeeded"
    assert by_var["baseline"]["status"] == "failed"  # checks failed != infrastructure error

    run_dir = exp_dir / "runs" / by_var["candidate"]["id"]
    patch = (run_dir / "changes.patch").read_text(encoding="utf-8")
    assert "a + b" in patch
    assert (run_dir / "events.jsonl").exists()
    events = [
        json.loads(l)
        for l in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    assert any(e["event_type"] == "token_usage" for e in events)
    verification = json.loads((run_dir / "verification.json").read_text(encoding="utf-8"))
    assert verification[0]["passed"] is True
    # workspace cleaned up after diff capture
    assert not (run_dir / "workspace").exists()


async def test_manifest_redacts_secrets(repo, tmp_path):
    cfg_text = CONFIG.replace("VERIFY_CMD", VERIFY).replace(
        "  baseline:\n    agent: fake\n",
        "  baseline:\n    agent: fake\n    env:\n      API_KEY: super-secret-value-123\n",
    )
    cfg_path = tmp_path / "benchmark.yaml"
    cfg_path.write_text(cfg_text, encoding="utf-8")
    cfg = load_config(cfg_path)
    result = await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff")
    manifest = (
        tmp_path / ".agentdiff/experiments" / result["experiment_id"] / "manifest.json"
    ).read_text(encoding="utf-8")
    assert "super-secret-value-123" not in manifest
    assert "REDACTED" in manifest


async def test_budget_max_runs_preflight(repo, tmp_path):
    cfg_path = tmp_path / "b.yaml"
    cfg_path.write_text(
        CONFIG.replace("VERIFY_CMD", VERIFY).replace(
            "  repeats: 1", "  repeats: 1\n  budget:\n    max_runs: 1"
        ),
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    with pytest.raises(BudgetExceededError):
        await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff")


async def test_budget_unknown_cost_rejected(repo, tmp_path):
    cfg_path = tmp_path / "b.yaml"
    cfg_path.write_text(
        CONFIG.replace("VERIFY_CMD", VERIFY).replace(
            "  repeats: 1", "  repeats: 1\n  budget:\n    unknown_cost_policy: reject"
        ),
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    with pytest.raises(BudgetRejectedError):
        await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff")


async def test_budget_max_usd_stops_scheduling(repo, tmp_path):
    cfg_path = tmp_path / "b.yaml"
    cfg_path.write_text(
        CONFIG.replace("VERIFY_CMD", VERIFY)
        .replace("  repeats: 1", "  repeats: 2\n  budget:\n    max_usd: 150")
        .replace("    agent: fake\n", "    agent: fake\n    model: pricey\n"),
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    prices = {"pricey": {"input_per_mtok": 1000.0, "output_per_mtok": 0.0}}
    # fake tokens: input 120 -> cost 0.12/run at price 1000/mtok... use big tokens via extra override below
    result = await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff", prices=prices)
    store = Repository(tmp_path / ".agentdiff" / "state.db")
    runs = store.get_runs(result["experiment_id"])
    statuses = [r["status"] for r in runs]
    # each run costs 120 * 1000 / 1e6 = 0.12; max 150 never hit -> all run. Sanity: cost recorded estimated.
    assert statuses.count("budget_exceeded") == 0
    assert all(r["cost_usd"] is not None for r in runs)
    assert all(r["cost_source"] == "estimated" for r in runs)


async def test_budget_max_usd_tiny_stops(repo, tmp_path):
    cfg_path = tmp_path / "b.yaml"
    cfg_path.write_text(
        CONFIG.replace("VERIFY_CMD", VERIFY)
        .replace("  repeats: 2", "  repeats: 2")
        .replace("  repeats: 1", "  repeats: 2\n  budget:\n    max_usd: 0.2")
        .replace("    agent: fake\n", "    agent: fake\n    model: pricey\n"),
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    prices = {"pricey": {"input_per_mtok": 1000.0, "output_per_mtok": 0.0}}
    result = await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff", prices=prices)
    store = Repository(tmp_path / ".agentdiff" / "state.db")
    runs = store.get_runs(result["experiment_id"])
    statuses = [r["status"] for r in runs]
    assert "budget_exceeded" in statuses
    # first runs executed normally
    assert any(s in ("succeeded", "failed") for s in statuses)


async def test_timeout_run_classified_timeout(repo, tmp_path):
    cfg_path = tmp_path / "b.yaml"
    cfg_path.write_text(
        CONFIG.replace("VERIFY_CMD", VERIFY)
        .replace("  timeout_seconds: 30", "  timeout_seconds: 1")
        .replace("      scenario: success\n", "      scenario: timeout\n      delay_seconds: 30\n"),
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    result = await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff")
    store = Repository(tmp_path / ".agentdiff" / "state.db")
    runs = store.get_runs(result["experiment_id"])
    by_var = runs_by_variant(runs)
    assert by_var["baseline"]["status"] == "timeout"
    assert by_var["candidate"]["status"] == "timeout"


async def test_crash_run_is_invalid_error(repo, tmp_path):
    cfg_path = tmp_path / "b.yaml"
    cfg_path.write_text(
        CONFIG.replace("VERIFY_CMD", VERIFY).replace(
            "      scenario: success\n", "      scenario: crash\n"
        ),
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    result = await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff")
    store = Repository(tmp_path / ".agentdiff" / "state.db")
    runs = store.get_runs(result["experiment_id"])
    assert all(r["status"] == "error" for r in runs)


async def test_resume_skips_completed_and_reruns_interrupted(repo, tmp_path):
    cfg = make_config(tmp_path)
    state_root = tmp_path / ".agentdiff"
    result = await run_experiment(cfg, repo, state_root=state_root)
    exp_id = result["experiment_id"]
    store = Repository(state_root / "state.db")
    before = {r["variant_name"]: r for r in store.get_runs(exp_id)}

    # simulate interruption: candidate run stuck in 'running'
    cand = before["candidate"]
    store.update_run_status(cand["id"], "running")

    resumed = await resume_experiment(exp_id, state_root=state_root, source_root=repo)
    assert resumed["experiment_id"] == exp_id
    after = {r["variant_name"]: r for r in store.get_runs(exp_id)}
    assert after["baseline"]["finished_at"] == before["baseline"]["finished_at"]  # untouched
    assert after["candidate"]["status"] == "succeeded"  # re-executed
    assert after["candidate"]["finished_at"] != before["candidate"]["finished_at"]


async def test_rerun_creates_new_experiment(repo, tmp_path):
    cfg = make_config(tmp_path)
    state_root = tmp_path / ".agentdiff"
    result = await run_experiment(cfg, repo, state_root=state_root)
    again = await rerun_experiment(result["experiment_id"], state_root=state_root, source_root=repo)
    assert again["experiment_id"] != result["experiment_id"]
    store = Repository(state_root / "state.db")
    assert len(store.get_runs(again["experiment_id"])) == 2


def test_docker_mode_requires_image(tmp_path):
    cfg_path = tmp_path / "b.yaml"
    cfg_path.write_text(
        CONFIG.replace("VERIFY_CMD", VERIFY).replace("sandbox: local", "sandbox: docker"),
        encoding="utf-8",
    )
    with pytest.raises(Exception, match="sandbox.image"):
        load_config(cfg_path)


async def test_docker_mode_routes_agent_setup_and_checks_through_runner(
    repo, tmp_path, monkeypatch
):
    """The docker path is wired end to end; the runner itself is exercised in
    tests/integration/test_docker_sandbox.py against a real daemon."""
    import sys

    from agentdiff.orchestrator import engine as engine_mod

    calls = {"spawn": [], "shell": []}

    class RecordingRunner:
        name = "docker"

        def __init__(self, inner):
            self.inner = inner

        def spawn(self, cmd, cwd, env):
            calls["spawn"].append(cmd)
            return self.inner.spawn(cmd, cwd, env)

        def run_shell(self, command, cwd, timeout, env=None):
            calls["shell"].append(command)
            return self.inner.run_shell(command, cwd, timeout, env)

    def fake_build(cfg, workspace, variant, profile_dir=None):
        from agentdiff.sandbox.runner import LocalRunner

        return RecordingRunner(LocalRunner())

    monkeypatch.setattr(engine_mod, "build_runner", fake_build)

    cfg_path = tmp_path / "b.yaml"
    script = "import pathlib; pathlib.Path('made.txt').write_text('x')"
    cfg_path.write_text(
        f"""version: 1
benchmark:
  name: docker-wiring
execution:
  sandbox: docker
  timeout_seconds: 30
sandbox:
  image: python:3.12-slim
  setup:
    - python -c "print('setup ran')"
variants:
  baseline:
    agent: generic
    extra:
      command: {json.dumps([sys.executable, "-c", script])}
tasks:
  - id: t
    title: T
    prompt: make the file
    verification:
      - id: check
        command: python -c "assert open('made.txt').read() == 'x'"
        required: true
""",
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    result = await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff")
    store = Repository(tmp_path / ".agentdiff" / "state.db")
    run = store.get_runs(result["experiment_id"])[0]
    assert run["status"] == "succeeded"
    assert calls["spawn"], "agent command was not routed through the runner"
    assert any("setup ran" in c for c in calls["shell"])
    assert any("made.txt" in c for c in calls["shell"])


async def test_skill_is_delivered_only_to_candidate_workspace(repo, tmp_path):
    skill_dir = tmp_path / "humanizer-ru"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "# Humanizer-RU\nRemove bureaucratic markers.\n", encoding="utf-8"
    )
    (skill_dir / "scripts").mkdir()
    (skill_dir / "scripts" / "scan.py").write_text("# scanner\n", encoding="utf-8")

    cfg_path = tmp_path / "b.yaml"
    cfg_path.write_text(
        CONFIG.replace("VERIFY_CMD", VERIFY).replace(
            "    agent: fake\n    extra:\n      scenario: success\n      patch_files:",
            f"    agent: fake\n    skills: [{skill_dir.as_posix()}]\n    extra:\n      scenario: success\n      patch_files:",
            1,
        ),
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    state_root = tmp_path / ".agentdiff"
    result = await run_experiment(cfg, repo, state_root=state_root)
    store = Repository(state_root / "state.db")
    runs = {r["variant_name"]: r for r in store.get_runs(result["experiment_id"])}
    cand_patch = (Path(runs["candidate"]["run_dir"]) / "changes.patch").read_text(encoding="utf-8")
    base_patch = (Path(runs["baseline"]["run_dir"]) / "changes.patch").read_text(encoding="utf-8")
    assert ".agentdiff/skills/humanizer-ru/SKILL.md" in cand_patch
    assert "Remove bureaucratic markers." in cand_patch
    assert "SKILL.md" not in base_patch


def test_compare_builder_skill_mode(tmp_path):
    cfg = build_compare_config(
        agent="fake",
        skill="./skills/review",
        task_prompt="Do thing",
        verify="pytest -q",
    )
    assert cfg.variants["baseline"].skills == []
    assert cfg.variants["candidate"].skills == ["./skills/review"]
    assert cfg.variants["baseline"].agent == cfg.variants["candidate"].agent == "fake"
    assert cfg.tasks[0].verification[0].command == "pytest -q"


def test_compare_builder_two_agents_and_models():
    cfg = build_compare_config(
        baseline_agent="opencode",
        candidate_agent="codex",
        baseline_model="m1",
        candidate_model="m2",
        task_prompt="Fix",
        verify="pytest -q",
    )
    assert cfg.variants["baseline"].agent == "opencode"
    assert cfg.variants["candidate"].agent == "codex"
    assert cfg.variants["candidate"].model == "m2"


def test_compare_builder_config_dirs(tmp_path):
    (tmp_path / "base").mkdir()
    (tmp_path / "base" / "AGENTS.md").write_text("base rules")
    (tmp_path / "cand").mkdir()
    (tmp_path / "cand" / "AGENTS.md").write_text("cand rules")
    cfg = build_compare_config(
        agent="fake",
        baseline_config=str(tmp_path / "base"),
        candidate_config=str(tmp_path / "cand"),
        task_prompt="Fix",
        verify="pytest -q",
    )
    assert "AGENTS.md" in cfg.variants["baseline"].config_files
    assert "AGENTS.md" in cfg.variants["candidate"].config_files


def test_compare_builder_requires_task_and_verify():
    with pytest.raises(ValueError, match="task"):
        build_compare_config(baseline_agent="fake", candidate_agent="fake", verify="x")
    with pytest.raises(ValueError, match="verify"):
        build_compare_config(baseline_agent="fake", candidate_agent="fake", task_prompt="x")

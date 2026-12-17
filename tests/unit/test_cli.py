import json
import sqlite3
import subprocess
import sys

import pytest
from typer.testing import CliRunner

from agentdiff.cli.app import app

runner = CliRunner()


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


@pytest.fixture
def work_repo(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("def add(a, b):\n    return a - b\n")
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@t.t")
    git(repo, "config", "user.name", "T")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "initial")
    monkeypatch.chdir(repo)
    return repo


VERIFY = f'{sys.executable} -c "import app; assert app.add(2,3)==5"'

FAKE_CONFIG = """
version: 1
benchmark:
  name: cli-bench
execution:
  timeout_seconds: 30
sandbox:
  image: python:3.12-slim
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
    prompt: "Fix add()."
    verification:
      - id: unit
        command: VERIFY_CMD
evaluation:
  gates:
    - metric: success_rate
      relative_to: baseline
      min_delta_percentage_points: -5
report:
  formats: [html, markdown, json]
"""


def write_config(repo, text=FAKE_CONFIG):
    d = repo / ".agentdiff"
    d.mkdir(exist_ok=True)
    (d / "benchmark.yaml").write_text(text.replace("VERIFY_CMD", VERIFY), encoding="utf-8")
    return d / "benchmark.yaml"


def test_help_and_version():
    r = runner.invoke(app, ["--help"])
    assert r.exit_code == 0
    for cmd in [
        "init",
        "doctor",
        "validate",
        "run",
        "compare",
        "results",
        "show",
        "report",
        "rerun",
        "resume",
        "clean",
        "discover",
        "badge",
        "schema",
    ]:
        assert cmd in r.output
    r2 = runner.invoke(app, ["--version"])
    assert r2.exit_code == 0
    assert "2.0.0" in r2.output


def test_schema_command():
    r = runner.invoke(app, ["schema"])
    assert r.exit_code == 0
    data = json.loads(r.output)
    assert data["title"] == "BenchmarkConfig"


def test_init_and_validate(work_repo):
    r = runner.invoke(app, ["init"])
    assert r.exit_code == 0, r.output
    assert (work_repo / ".agentdiff" / "benchmark.yaml").exists()
    assert (work_repo / ".agentdiff" / "tasks").is_dir()
    assert (work_repo / ".agentdiff" / "variants").is_dir()
    assert (work_repo / ".agentdiff" / ".gitignore").exists()
    r2 = runner.invoke(app, ["validate"])
    assert r2.exit_code == 0, r2.output


def test_init_refuses_overwrite(work_repo):
    assert runner.invoke(app, ["init"]).exit_code == 0
    r = runner.invoke(app, ["init"])
    assert r.exit_code != 0
    assert runner.invoke(app, ["init", "--force"]).exit_code == 0


def test_doctor_json(work_repo):
    write_config(work_repo)
    r = runner.invoke(app, ["doctor", "--json"])
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    assert data["git"]["available"] is True
    assert data["config"]["valid"] is True
    agents = {a["agent"]: a for a in data["agents"]}
    assert agents["fake"]["installed"] is True
    assert "opencode" in agents


def test_validate_bad_config_reports_field(work_repo):
    d = work_repo / ".agentdiff"
    d.mkdir()
    (d / "benchmark.yaml").write_text(
        "version: 1\nbenchmark:\n  name: x\n  bogus: 1\nvariants:\n  b:\n    agent: fake\n"
        "tasks:\n  - id: t\n    title: T\n    prompt: x\n",
        encoding="utf-8",
    )
    r = runner.invoke(app, ["validate"])
    assert r.exit_code != 0
    assert "bogus" in r.output


def test_run_compare_results_report_badge_flow(work_repo):
    cfg_path = write_config(work_repo)
    r = runner.invoke(app, ["run", "--config", str(cfg_path), "--json"])
    assert r.exit_code == 0, r.output
    payload = json.loads(r.output.strip().splitlines()[-1])
    exp_id = payload["experiment_id"]
    assert payload["gates_passed"] is True
    state = work_repo / ".agentdiff"
    assert (state / "state.db").exists()
    exp_dir = state / "experiments" / exp_id
    assert (exp_dir / "reports" / "index.html").exists()
    assert (exp_dir / "reports" / "report.md").exists()
    assert (exp_dir / "reports" / "report.json").exists()

    r = runner.invoke(app, ["results", "--json"])
    assert r.exit_code == 0
    listed = json.loads(r.output)
    assert any(e["id"] == exp_id for e in listed)

    r = runner.invoke(app, ["show", exp_id, "--json"])
    assert r.exit_code == 0
    shown = json.loads(r.output)
    assert shown["variants"]["candidate"]["success_rate"] == 1.0

    r = runner.invoke(app, ["report", exp_id, "--format", "markdown"])
    assert r.exit_code == 0, r.output
    assert (exp_dir / "reports" / "report.md").exists()

    r = runner.invoke(app, ["badge", exp_id, "--metric", "success_rate"])
    assert r.exit_code == 0
    assert "<svg" in r.output
    assert "100% success" in r.output

    r = runner.invoke(app, ["rerun", exp_id, "--json"])
    assert r.exit_code == 0, r.output
    new_id = json.loads(r.output.strip().splitlines()[-1])["experiment_id"]
    assert new_id != exp_id

    r = runner.invoke(app, ["resume", exp_id, "--json"])
    assert r.exit_code == 0, r.output
    assert json.loads(r.output.strip().splitlines()[-1])["experiment_id"] == exp_id


def test_run_gate_failure_exit_code(work_repo):
    text = FAKE_CONFIG.replace(
        "min_delta_percentage_points: -5", "min_delta_percentage_points: 200"
    )
    cfg_path = write_config(work_repo, text)
    r = runner.invoke(app, ["run", "--config", str(cfg_path), "--json"])
    assert r.exit_code == 1
    payload = json.loads(r.output.strip().splitlines()[-1])
    assert payload["gates_passed"] is False


def test_compare_skill_dry_run_and_run(work_repo):
    skill_dir = work_repo / "skills" / "review"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("# review skill\n")
    r = runner.invoke(
        app,
        [
            "compare",
            "--agent",
            "fake",
            "--skill",
            "./skills/review",
            "--task",
            "Fix add",
            "--verify",
            VERIFY,
            "--dry-run",
        ],
    )
    assert r.exit_code == 0, r.output
    assert "review" in r.output

    r = runner.invoke(
        app,
        [
            "compare",
            "--agent",
            "fake",
            "--skill",
            "./skills/review",
            "--task",
            "Fix add",
            "--verify",
            VERIFY,
            "--json",
        ],
    )
    assert r.exit_code == 0, r.output
    payload = json.loads(r.output.strip().splitlines()[-1])
    exp_dir = work_repo / ".agentdiff" / "experiments" / payload["experiment_id"]
    manifest = json.loads((exp_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["config"]["variants"]["candidate"]["skills"] == ["./skills/review"]


def test_compare_two_agents_dry_run():
    r = runner.invoke(
        app,
        [
            "compare",
            "--baseline",
            "opencode",
            "--candidate",
            "codex",
            "--baseline-model",
            "m1",
            "--candidate-model",
            "m2",
            "--task",
            "Fix it",
            "--verify",
            "pytest -q",
            "--dry-run",
        ],
    )
    assert r.exit_code == 0, r.output
    assert "opencode" in r.output and "codex" in r.output and "m2" in r.output


def test_discover_cli(work_repo):
    (work_repo / "app.py").write_text("def add(a, b):\n    return a + b\n")
    (work_repo / "test_app.py").write_text(
        "from app import add\n\ndef test_add():\n    assert add(2,3)==5\n"
    )
    git(work_repo, "add", "-A")
    git(work_repo, "commit", "-qm", "fix: correct add implementation")
    r = runner.invoke(app, ["discover", "--since", "365d", "--limit", "5"])
    assert r.exit_code == 0, r.output
    assert "fix: correct add" in r.output

    out_dir = work_repo / "discovered"
    r = runner.invoke(
        app, ["discover", "--since", "365d", "--limit", "5", "--output", str(out_dir)]
    )
    assert r.exit_code == 0, r.output
    assert list(out_dir.glob("*.yaml"))


def test_clean_removes_old_experiments(work_repo):
    cfg_path = write_config(work_repo)
    r = runner.invoke(app, ["run", "--config", str(cfg_path), "--json"])
    exp_id = json.loads(r.output.strip().splitlines()[-1])["experiment_id"]
    db = sqlite3.connect(str(work_repo / ".agentdiff" / "state.db"))
    db.execute("UPDATE experiments SET created_at='2020-01-01T00:00:00+00:00'")
    db.commit()
    db.close()
    exp_dir = work_repo / ".agentdiff" / "experiments" / exp_id
    assert exp_dir.exists()
    r = runner.invoke(app, ["clean", "--older-than", "30d", "--yes"])
    assert r.exit_code == 0, r.output
    assert not exp_dir.exists()


def test_clean_requires_confirmation(work_repo):
    cfg_path = write_config(work_repo)
    r = runner.invoke(app, ["run", "--config", str(cfg_path), "--json"])
    exp_id = json.loads(r.output.strip().splitlines()[-1])["experiment_id"]
    db = sqlite3.connect(str(work_repo / ".agentdiff" / "state.db"))
    db.execute("UPDATE experiments SET created_at='2020-01-01T00:00:00+00:00'")
    db.commit()
    db.close()
    r = runner.invoke(app, ["clean", "--older-than", "30d"], input="n\n")
    assert r.exit_code == 0
    assert (work_repo / ".agentdiff" / "experiments" / exp_id).exists()

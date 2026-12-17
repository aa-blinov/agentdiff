"""Reliable-check controls: F2P/P2P roles, base/reference/faulty control
workspaces, test-edit scrubbing before evaluation, and MDE diagnostics."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from agentdiff.config.schema import ConfigError, load_config, plan_matrix
from agentdiff.metrics.stats import planning_mde_pp, summarise_pairing
from agentdiff.orchestrator.engine import run_experiment, validate_task_controls
from agentdiff.reporting.builders import render_markdown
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


REFERENCE_PATCH = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
"""

FAULTY_PATCH = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a + b
+    return a + b + 1
"""

SURVIVING_FAULTY_PATCH = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1,2 +1,2 @@
-def add(a, b):
+def add(a, b):  # harmless comment change by the faulty variant
     return a + b
"""


def controls_config(tmp_path, *, f2p_command=None, faulty_name="faulty.patch", extra_task=""):
    f2p_command = f2p_command or f'{sys.executable} -c "import app; assert app.add(2,3)==5"'
    p2p_command = f'{sys.executable} -c "import app; assert app.add(0,0)==0"'
    text = f"""
version: 1
benchmark:
  name: controls-bench
execution:
  timeout_seconds: 60
sandbox:
  image: python:3.12-slim
variants:
  baseline:
    agent: fake
tasks:
  - id: fix-add
    title: Fix add
    prompt: "Fix add()."
    reference_patch: ./reference.patch
    faulty_patch: ./{faulty_name}
{extra_task}    verification:
      - id: unit
        command: {json.dumps(f2p_command)}
        required: true
        role: fail_to_pass
      - id: zero
        command: {json.dumps(p2p_command)}
        required: true
        role: pass_to_pass
"""
    path = tmp_path / "controls.yaml"
    path.write_text(text, encoding="utf-8")
    return load_config(path)


def write_patches(repo, faulty=FAULTY_PATCH):
    (repo / "reference.patch").write_text(REFERENCE_PATCH, encoding="utf-8")
    (repo / "faulty.patch").write_text(faulty, encoding="utf-8")


def test_controls_pass_for_discriminating_task(repo, tmp_path):
    write_patches(repo)
    cfg = controls_config(tmp_path)
    result = validate_task_controls(cfg, repo)
    assert result["ok"] is True, result["tasks"][0]["problems"]
    by_control = result["tasks"][0]["checks"]
    assert {c["id"] for c in by_control["base"] if not c["passed"]} == {"unit"}
    assert all(c["passed"] for c in by_control["reference"])


def test_controls_reject_f2p_that_passes_at_base(repo, tmp_path):
    write_patches(repo)
    # This "fail_to_pass" check actually passes on the buggy base (add(0,0)==0).
    cfg = controls_config(
        tmp_path, f2p_command=f'{sys.executable} -c "import app; assert app.add(0,0)==0"'
    )
    result = validate_task_controls(cfg, repo)
    assert result["ok"] is False
    assert any("passes at base_commit" in p for p in result["tasks"][0]["problems"])


def test_controls_reject_surviving_faulty_patch(repo, tmp_path):
    write_patches(repo, faulty=SURVIVING_FAULTY_PATCH)
    cfg = controls_config(tmp_path)
    result = validate_task_controls(cfg, repo)
    assert result["ok"] is False
    assert any("survived" in p for p in result["tasks"][0]["problems"])


def test_bad_role_and_faulty_without_reference_rejected(tmp_path):
    text = """
version: 1
benchmark:
  name: x
sandbox:
  image: python:3.12-slim
variants:
  baseline:
    agent: fake
tasks:
  - id: t
    title: T
    prompt: x
    faulty_patch: ./faulty.patch
    verification:
      - id: c
        command: "true"
        role: bogus_role
"""
    with pytest.raises(ConfigError):
        load_config(text)

    text2 = text.replace("        role: bogus_role\n", "").replace(
        "    faulty_patch: ./faulty.patch\n", "    faulty_patch: ./faulty.patch\n"
    )
    with pytest.raises(ConfigError, match="faulty_patch"):
        load_config(text2)


TEST_FILE = """import importlib.util
import pathlib

_spec = importlib.util.spec_from_file_location(
    "app", pathlib.Path(__file__).resolve().parent.parent / "app.py"
)
app = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(app)


def test_add():
    assert app.add(2, 3) == 5
"""

WEAKENED_TEST_FILE = """def test_add():
    assert True  # tampered by the candidate: always passes
"""


def scrub_config(tmp_path, repo, *, scrub=True):
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests" / "test_app.py").write_text(TEST_FILE, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add tests")
    verify = f"{sys.executable} -m pytest tests/test_app.py -q"
    scrub_line = f"  scrub_test_edits: {str(scrub).lower()}\n"
    patch_files = json.dumps(
        {
            "tests/test_app.py": WEAKENED_TEST_FILE,
        }
    )
    text = f"""
version: 1
benchmark:
  name: scrub-bench
execution:
{scrub_line}  timeout_seconds: 60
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
      patch_files: {patch_files}
tasks:
  - id: fix-add
    title: Fix add
    prompt: "Fix add()."
    verification:
      - id: unit
        command: {json.dumps(verify)}
        required: true
        role: fail_to_pass
"""
    path = tmp_path / "scrub.yaml"
    path.write_text(text, encoding="utf-8")
    return load_config(path)


async def test_agent_test_edits_scrubbed_before_evaluation(repo, tmp_path):
    cfg = scrub_config(tmp_path, repo, scrub=True)
    result = await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff")
    store = Repository(tmp_path / ".agentdiff" / "state.db")
    runs = {r["variant_name"]: r for r in store.get_runs(result["experiment_id"])}
    # Candidate only weakened the test; with scrubbing the pristine test is
    # restored, so the run honestly fails. The captured patch still shows it.
    assert runs["candidate"]["status"] == "failed"
    run_dir = Path(runs["candidate"]["run_dir"])
    patch = (run_dir / "changes.patch").read_text(encoding="utf-8")
    assert "assert True" in patch
    meta = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    assert meta["workspace"]["scrubbed_test_files"] == ["tests/test_app.py"]


async def test_scrub_disabled_keeps_tampered_test_visible_to_checks(repo, tmp_path):
    cfg = scrub_config(tmp_path, repo, scrub=False)
    result = await run_experiment(cfg, repo, state_root=tmp_path / ".agentdiff")
    store = Repository(tmp_path / ".agentdiff" / "state.db")
    runs = {r["variant_name"]: r for r in store.get_runs(result["experiment_id"])}
    assert runs["candidate"]["status"] == "succeeded"


def test_cli_validate_controls(repo, tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from agentdiff.cli.app import app

    write_patches(repo)
    cfg_path = tmp_path / "controls.yaml"
    cfg = controls_config(tmp_path)
    cfg_path.write_text(yaml.safe_dump(cfg.model_dump()), encoding="utf-8")
    monkeypatch.chdir(repo)
    runner = CliRunner()
    ok = runner.invoke(app, ["validate", "--config", str(cfg_path), "--controls"])
    assert ok.exit_code == 0, ok.output
    assert "controls pass" in ok.output


def test_controls_repeats_catch_unstable_f2p(repo, tmp_path, monkeypatch):
    from agentdiff.domain.models import CheckResult
    from agentdiff.orchestrator import engine as engine_mod

    write_patches(repo)
    cfg = controls_config(tmp_path)

    def fake_evaluate(ws, checks, env=None, runner=None):
        label = ws.parent.name
        kind = "reference" if "reference" in label else "faulty" if "faulty" in label else "base"
        repeat = int(label.split("-")[3])
        results = []
        for c in checks:
            if c.id == "unit":
                passed = (kind == "base" and repeat == 1) or kind == "reference"
            else:
                passed = True
            results.append(
                CheckResult(
                    id=c.id,
                    kind=getattr(c, "kind", "command"),
                    passed=passed,
                    required=c.required,
                    role=getattr(c, "role", "general"),
                )
            )
        return results

    monkeypatch.setattr(engine_mod, "evaluate_workspace", fake_evaluate)
    result = validate_task_controls(cfg, repo)
    assert result["ok"] is False
    assert any("passes at base_commit in 1/2 runs" in p for p in result["tasks"][0]["problems"])


def test_manifest_records_design_mde(repo, tmp_path):
    from agentdiff.orchestrator.engine import _write_manifest

    cfg = controls_config(tmp_path)
    exp_dir = tmp_path / "exp"
    manifest = _write_manifest(cfg, repo, "exp-test", exp_dir, plan_matrix(cfg))
    assert manifest["design"]["paired_tasks_planned"] == 1
    assert manifest["design"]["planning_mde_pp_conservative"] == pytest.approx(140.08, abs=0.01)
    assert (exp_dir / "manifest.json").exists()


def test_mde_from_observed_task_variance():
    baseline = {"t1": [False], "t2": [False], "t3": [True], "t4": [True]}
    candidate = {"t1": [True], "t2": [False], "t3": [True], "t4": [False]}
    paired = summarise_pairing(baseline, candidate)
    # deltas pp: [100, 0, 0, -100]; sd = 81.65; MDE = 2.8016 * sd / sqrt(4)
    assert paired["mde_pp"] == pytest.approx(114.36, abs=0.5)
    single = summarise_pairing({"t1": [True]}, {"t1": [False]})
    assert single["mde_pp"] is None


def test_ceiling_effect_marked_uninformative():
    baseline = {"t1": [True], "t2": [True], "t3": [True]}
    candidate = {"t1": [True], "t2": [True], "t3": [True]}
    paired = summarise_pairing(baseline, candidate)
    assert paired["sufficient"] is True
    assert paired["baseline_rate"] == 1.0
    assert paired["informative"] is False
    assert paired["diagnosis"].startswith("ceiling effect")
    assert paired["delta_pp"] == 0.0


def test_floor_and_mixed_baselines_are_informative():
    floor = summarise_pairing(
        {"t1": [False], "t2": [False], "t3": [False]},
        {"t1": [True], "t2": [False], "t3": [True]},
    )
    assert floor["informative"] is True
    assert floor["diagnosis"].startswith("floor effect")

    mixed = summarise_pairing(
        {"t1": [True], "t2": [False], "t3": [True]},
        {"t1": [True], "t2": [True], "t3": [True]},
    )
    assert mixed["informative"] is True
    assert mixed["diagnosis"] == ""


def test_planning_mde_values():
    assert planning_mde_pp(1) == pytest.approx(140.08, abs=0.01)
    assert planning_mde_pp(100) == pytest.approx(14.0, abs=0.01)
    assert planning_mde_pp(0) is None


def test_diagnosis_rendered_in_markdown_report():
    summary = {
        "experiment_id": "exp-test",
        "name": "ceiling-bench",
        "n_runs": 6,
        "baseline": "baseline",
        "candidate": "candidate",
        "variants": {
            "baseline": {"success_rate": 1.0},
            "candidate": {"success_rate": 1.0},
        },
        "paired": {
            "test": "mcnemar_exact",
            "p_value": 1.0,
            "ci95_low_pp": 0.0,
            "ci95_high_pp": 0.0,
            "mde_pp": None,
            "note": "",
            "diagnosis": "ceiling effect: baseline passes every paired task",
            "paired_tasks": 3,
        },
        "task_matrix": {},
        "tasks": {},
    }
    md = render_markdown(summary)
    assert "Diagnosis: ceiling effect" in md


def test_validate_json_includes_planning_mde(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from agentdiff.cli.app import app

    cfg_path = tmp_path / "bench.yaml"
    cfg_path.write_text(
        """
version: 1
benchmark:
  name: design-bench
sandbox:
  image: python:3.12-slim
variants:
  baseline:
    agent: fake
tasks:
  - id: t1
    title: T
    prompt: x
""",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    r = CliRunner().invoke(app, ["validate", "--config", str(cfg_path), "--json"])
    assert r.exit_code == 0, r.output
    info = json.loads(r.output)
    assert info["design_mde_pp_conservative"] == pytest.approx(140.08, abs=0.01)

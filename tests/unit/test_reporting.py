import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from agentdiff.config.schema import load_config
from agentdiff.orchestrator.engine import run_experiment
from agentdiff.reporting.badges import badge_svg, render_badge_for_metric
from agentdiff.reporting.builders import render_html, render_markdown
from agentdiff.reporting.gates import evaluate_gates
from agentdiff.reporting.reports import report_experiment
from agentdiff.reporting.summary import build_summary


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


VERIFY = f'{sys.executable} -c "import app; assert app.add(2,3)==5"'

CONFIG = """
version: 1
benchmark:
  name: report-bench
execution:
  repeats: 1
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
      tokens:
        input: 60
        output: 10
tasks:
  - id: fix-add
    title: "Fix <script>alert(1)</script> add"
    prompt: "Fix add()."
    verification:
      - id: unit
        command: VERIFY_CMD
evaluation:
  gates:
    - metric: success_rate
      relative_to: baseline
      min_delta_percentage_points: -5
"""


@pytest.fixture
async def experiment(tmp_path):
    src = tmp_path / "repo"
    src.mkdir()
    (src / "app.py").write_text("def add(a, b):\n    return a - b\n")
    git(src, "init", "-q")
    git(src, "config", "user.email", "t@t.t")
    git(src, "config", "user.name", "T")
    git(src, "add", "-A")
    git(src, "commit", "-qm", "initial")
    cfg_path = tmp_path / "b.yaml"
    cfg_path.write_text(CONFIG.replace("VERIFY_CMD", VERIFY), encoding="utf-8")
    cfg = load_config(cfg_path)
    state_root = tmp_path / ".agentdiff"
    result = await run_experiment(cfg, src, state_root=state_root)
    return state_root, result["experiment_id"]


def test_summary_variants_and_paired(experiment):
    state_root, exp_id = experiment
    summary = build_summary(state_root, exp_id)
    assert summary["experiment_id"] == exp_id
    assert summary["variants"]["candidate"]["success_rate"] == 1.0
    assert summary["variants"]["baseline"]["success_rate"] == 0.0
    assert summary["paired"]["delta_success_rate_pp"] == 100.0
    assert summary["paired"]["sufficient"] is False
    assert "Insufficient evidence" in summary["paired"]["note"]
    assert summary["task_matrix"]["fix-add"]["candidate"] == ["succeeded"]


def test_gates_pass_and_fail(experiment):
    state_root, exp_id = experiment
    summary = build_summary(state_root, exp_id)
    manifest_gates = summary["gates_config"]
    results = evaluate_gates(summary, manifest_gates)
    assert results[0]["passed"] is True
    assert results[0]["metric"] == "success_rate"

    strict = [
        {
            "metric": "success_rate",
            "relative_to": "baseline",
            "min_delta_percentage_points": 200.0,
            "max_ratio": None,
        }
    ]
    assert evaluate_gates(summary, strict)[0]["passed"] is False

    cost_gate = [
        {
            "metric": "estimated_cost_usd",
            "relative_to": "baseline",
            "min_delta_percentage_points": None,
            "max_ratio": 0.5,
        }
    ]
    # no pricing -> cost unknown -> gate cannot pass silently
    res = evaluate_gates(summary, cost_gate)
    assert res[0]["passed"] is False
    assert "unknown" in res[0]["detail"]


def test_markdown_report(experiment):
    state_root, exp_id = experiment
    summary = build_summary(state_root, exp_id)
    md = render_markdown(summary)
    assert "# AgentDiff report" in md
    assert "candidate" in md and "baseline" in md
    assert "100.0%" in md
    assert "fix-add" in md


def test_html_report_escapes_and_is_self_contained(experiment):
    state_root, exp_id = experiment
    summary = build_summary(state_root, exp_id)
    html = render_html(summary, state_root=state_root)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "http://" not in html and "https://" not in html
    assert "fix-add" in html
    # privacy default: patch content not embedded
    assert "a + b" not in html


def test_html_report_with_diffs_when_enabled(experiment):
    state_root, exp_id = experiment
    summary = build_summary(state_root, exp_id)
    html = render_html(summary, state_root=state_root, include_diffs=True)
    assert "a + b" in html


def test_report_experiment_writes_files(experiment, tmp_path):
    state_root, exp_id = experiment
    out = report_experiment(state_root, exp_id, formats=["html", "markdown", "json", "csv"])
    exp_dir = state_root / "experiments" / exp_id / "reports"
    assert (exp_dir / "index.html").exists()
    assert (exp_dir / "report.md").exists()
    assert (exp_dir / "report.json").exists()
    assert (exp_dir / "runs.csv").exists()
    data = json.loads((exp_dir / "report.json").read_text(encoding="utf-8"))
    assert data["experiment_id"] == exp_id
    assert out["html"].endswith("index.html")
    assert out["gates_passed"] is True


def test_badge_svg_valid_and_honest(experiment):
    state_root, exp_id = experiment
    summary = build_summary(state_root, exp_id)
    svg = render_badge_for_metric(summary, "success_rate")
    ET.fromstring(svg)  # well-formed XML
    assert "100% success" in svg
    generic = badge_svg("agentdiff", "benchmarked", "#007ec6")
    ET.fromstring(generic)
    assert "benchmarked" in generic


def test_badge_fewer_tokens(experiment):
    state_root, exp_id = experiment
    summary = build_summary(state_root, exp_id)
    svg = render_badge_for_metric(summary, "fewer_tokens")
    # baseline 150 tokens, candidate 70 -> ~53% fewer
    assert "53% fewer tokens" in svg


def test_redact_obj_keeps_numeric_token_counts_regression():
    from agentdiff.security.redact import redact_obj

    obj = {"input_tokens": 100, "usage": {"output_tokens": 5}}
    assert redact_obj(obj) == {"input_tokens": 100, "usage": {"output_tokens": 5}}


def test_badge_rejects_unknown_metric(experiment):
    state_root, exp_id = experiment
    summary = build_summary(state_root, exp_id)
    with pytest.raises(ValueError, match="metric"):
        render_badge_for_metric(summary, "bogus_metric")

"""Skill verdict: one unambiguous classification with evidence fields."""

from agentdiff.reporting.builders import render_markdown
from agentdiff.reporting.verdict import build_skill_verdict


def run_row(variant, task, passed, *, tokens=100, duration=10.0, files=None):
    return {
        "variant_name": variant,
        "task_id": task,
        "repeat_index": 0,
        "status": "succeeded" if passed else "failed",
        "total_tokens": tokens,
        "duration_seconds": duration,
        "files_changed": files or [],
        "checks": [{"id": "unit", "passed": passed, "required": True, "role": "fail_to_pass"}],
    }


def summary_with(paired, runs):
    return {
        "baseline": "baseline",
        "candidate": "candidate",
        "variants": {
            "baseline": {"skills": []},
            "candidate": {"skills": ["./skills/demo"]},
        },
        "paired": paired,
        "runs": runs,
    }


def paired(**kw):
    base = {
        "sufficient": True,
        "baseline_rate": 0.333333,
        "candidate_rate": 1.0,
        "delta_pp": 66.6667,
        "ci95_low_pp": 10.0,
        "ci95_high_pp": 100.0,
        "p_value": None,
        "paired_tasks": 3,
        "mde_pp": 40.0,
        "diagnosis": "",
        "note": "",
        "test": "paired_bootstrap",
    }
    base.update(kw)
    return base


def test_verdict_helps_with_flips_activation_and_cost():
    runs = []
    for i, task in enumerate(["t1", "t2", "t3"]):
        base_pass = task == "t3"
        runs.append(run_row("baseline", task, base_pass, tokens=100, files=["app.py"]))
        cand_files = ["app.py"]
        if task == "t1":
            cand_files.append(".agentdiff/skills/demo/SKILL.md")
        runs.append(run_row("candidate", task, True, tokens=150, duration=14.0, files=cand_files))
    verdict = build_skill_verdict(summary_with(paired(), runs))
    assert verdict["verdict"] == "helps"
    assert verdict["label"] == "HELPS"
    flips = verdict["criteria_flips"]
    assert len(flips) == 1
    assert flips[0]["baseline_passed"] == 1
    assert flips[0]["candidate_passed"] == 3
    assert flips[0]["flips_up"] == 2
    assert flips[0]["flips_down"] == 0
    assert verdict["activation"]["skill_overlay_files"] == [".agentdiff/skills/demo/SKILL.md"]
    assert verdict["behavior"]["token_delta_total"] == 150
    assert verdict["behavior"]["paired_runs"] == 3


def test_verdict_hurts_when_interval_below_zero():
    runs = [
        run_row("baseline", "t1", True),
        run_row("candidate", "t1", False),
    ]
    verdict = build_skill_verdict(
        summary_with(
            paired(
                baseline_rate=1.0 - 0.333333,
                candidate_rate=0.0,
                delta_pp=-66.6667,
                ci95_low_pp=-100.0,
                ci95_high_pp=-10.0,
            ),
            runs,
        )
    )
    assert verdict["verdict"] == "hurts"
    assert verdict["criteria_flips"][0]["flips_down"] == 1


def test_verdict_no_reliable_effect_when_interval_covers_zero():
    verdict = build_skill_verdict(summary_with(paired(ci95_low_pp=-20.0, ci95_high_pp=80.0), []))
    assert verdict["verdict"] == "no_reliable_effect"


def test_verdict_ceiling_is_unmeasured_even_when_sufficient():
    verdict = build_skill_verdict(
        summary_with(
            paired(
                baseline_rate=1.0,
                candidate_rate=1.0,
                delta_pp=0.0,
                ci95_low_pp=0.0,
                ci95_high_pp=0.0,
            ),
            [],
        )
    )
    assert verdict["verdict"] == "unmeasured_ceiling"
    assert verdict["label"].startswith("UNMEASURED")


def test_verdict_insufficient_below_three_paired_tasks():
    verdict = build_skill_verdict(
        summary_with(
            paired(
                sufficient=False,
                baseline_rate=0.0,
                paired_tasks=1,
                diagnosis="fewer than 3 paired tasks",
            ),
            [],
        )
    )
    assert verdict["verdict"] == "insufficient_evidence"


def test_verdict_rendered_in_markdown():
    runs = [
        run_row("baseline", "t1", False),
        run_row("candidate", "t1", True, files=[".agentdiff/skills/demo/SKILL.md"]),
    ]
    summary = summary_with(paired(), runs)
    summary.update(
        {
            "experiment_id": "exp-test",
            "name": "verdict-bench",
            "n_runs": 2,
            "task_matrix": {},
            "tasks": {},
        }
    )
    summary["verdict"] = build_skill_verdict(summary)
    md = render_markdown(summary)
    assert "## Skill verdict: HELPS" in md
    assert "Criterion `unit`" in md
    assert ".agentdiff/skills/demo/SKILL.md" in md

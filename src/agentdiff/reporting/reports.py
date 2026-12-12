from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from agentdiff.orchestrator.engine import experiment_dir
from agentdiff.reporting.badges import render_badge_for_metric
from agentdiff.reporting.builders import render_html, render_markdown
from agentdiff.reporting.gates import evaluate_gates, gates_passed
from agentdiff.reporting.summary import build_summary


def _runs_csv(summary: dict) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "run_id",
            "task_id",
            "variant",
            "repeat",
            "status",
            "duration_seconds",
            "agent_duration_seconds",
            "total_tokens",
            "cost_usd",
            "cost_source",
            "model",
            "agent_version",
        ]
    )
    for r in summary.get("runs", []):
        writer.writerow(
            [
                r.get("id"),
                r.get("task_id"),
                r.get("variant_name"),
                r.get("repeat_index"),
                r.get("status"),
                r.get("duration_seconds"),
                r.get("agent_duration_seconds"),
                r.get("total_tokens"),
                r.get("cost_usd"),
                r.get("cost_source"),
                r.get("model"),
                r.get("agent_version"),
            ]
        )
    return buf.getvalue()


def report_experiment(
    state_root: Path,
    exp_id: str,
    formats: list[str] | None = None,
    out_dir: Path | None = None,
    include_diffs: bool = False,
) -> dict:
    """Write reports for an experiment. Returns a dict of format -> path, plus gates info."""
    state_root = Path(state_root)
    summary = build_summary(state_root, exp_id)
    gate_results = evaluate_gates(summary, summary.get("gates_config", []))
    summary = {**summary, "gate_results": gate_results, "gates_passed": gates_passed(gate_results)}
    exp_dir = experiment_dir(state_root, exp_id)
    target = Path(out_dir) if out_dir else exp_dir / "reports"
    target.mkdir(parents=True, exist_ok=True)
    wanted = [f.lower() for f in (formats or ["markdown", "json"])]
    paths: dict[str, str] = {}
    for fmt in wanted:
        if fmt == "html":
            p = target / "index.html"
            p.write_text(
                render_html(summary, state_root=state_root, include_diffs=include_diffs),
                encoding="utf-8",
            )
            paths["html"] = str(p)
        elif fmt in ("markdown", "md"):
            p = target / "report.md"
            p.write_text(render_markdown(summary), encoding="utf-8")
            paths["markdown"] = str(p)
        elif fmt == "json":
            p = target / "report.json"
            p.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
            paths["json"] = str(p)
        elif fmt == "csv":
            p = target / "runs.csv"
            p.write_text(_runs_csv(summary), encoding="utf-8")
            paths["csv"] = str(p)
        elif fmt in ("badge", "svg"):
            p = target / "badge.svg"
            p.write_text(render_badge_for_metric(summary, "success_rate"), encoding="utf-8")
            paths["badge"] = str(p)
        else:
            raise ValueError(
                f"unsupported report format {fmt!r}; supported: html, markdown, json, csv, badge"
            )
    paths["gates_passed"] = summary["gates_passed"]  # type: ignore[assignment]
    return paths

from __future__ import annotations

import html
from pathlib import Path

from agentdiff.security.redact import redact


def _pct(rate) -> str:
    return "unknown" if rate is None else f"{rate * 100:.1f}%"


def _num(value, unit: str = "") -> str:
    if value is None:
        return "unknown"
    if isinstance(value, float):
        return f"{value:.2f}{unit}"
    return f"{value}{unit}"


def _delta_pct(base, cand) -> str:
    if base in (None, 0) or cand is None:
        return "n/a"
    d = (cand - base) / base * 100.0
    return f"{d:+.1f}%"


def _delta_pp(base, cand) -> str:
    if base is None or cand is None:
        return "n/a"
    return f"{(cand - base) * 100.0:+.1f} pp"


def render_markdown(summary: dict) -> str:
    baseline = summary.get("baseline")
    candidate = summary.get("candidate")
    variants = summary.get("variants", {})
    b = variants.get(baseline, {}) if baseline else {}
    c = variants.get(candidate, {}) if candidate else {}
    lines = [
        "# AgentDiff report",
        "",
        f"- Experiment: `{summary.get('experiment_id')}` ({summary.get('name') or 'unnamed'})",
        f"- Runs: {summary.get('n_runs')}  |  Baseline: `{baseline}`  |  Candidate: `{candidate}`",
        "",
        "| Metric | Baseline | Candidate | Delta |",
        "|---|---|---|---|",
        f"| Success rate | {_pct(b.get('success_rate'))} | {_pct(c.get('success_rate'))} | {_delta_pp(b.get('success_rate'), c.get('success_rate'))} |",
        f"| Median duration (s) | {_num(b.get('median_duration_seconds'))} | {_num(c.get('median_duration_seconds'))} | {_delta_pct(b.get('median_duration_seconds'), c.get('median_duration_seconds'))} |",
        f"| Total tokens | {_num(b.get('total_tokens'))} | {_num(c.get('total_tokens'))} | {_delta_pct(b.get('total_tokens'), c.get('total_tokens'))} |",
        f"| Total cost (USD, est./reported) | {_num(b.get('total_cost_usd'))} | {_num(c.get('total_cost_usd'))} | {_delta_pct(b.get('total_cost_usd'), c.get('total_cost_usd'))} |",
        "",
    ]
    paired = summary.get("paired", {})
    if paired.get("test"):
        stats_line = f"Paired test: `{paired.get('test')}`"
        if paired.get("p_value") is not None:
            stats_line += f", p = {paired['p_value']}"
        if paired.get("ci95_low_pp") is not None:
            stats_line += (
                f", 95% CI [{paired['ci95_low_pp']:+.1f}, {paired['ci95_high_pp']:+.1f}] pp"
            )
        if paired.get("mde_pp") is not None:
            stats_line += f", MDE ≈ {paired['mde_pp']:.1f} pp (80% power, observed task variance)"
        lines += [stats_line, ""]
    if paired.get("note"):
        lines += [f"> {paired['note']} (paired tasks: {paired.get('paired_tasks')})", ""]
    if paired.get("diagnosis"):
        lines += [f"> Diagnosis: {paired['diagnosis']}", ""]
    verdict = summary.get("verdict") or {}
    if verdict.get("label"):
        lines += [f"## Skill verdict: {verdict['label']}", ""]
        for reason in verdict.get("reasons", []):
            lines.append(f"- {reason}")
        for flip in verdict.get("criteria_flips", []):
            lines.append(
                f"- Criterion `{flip['check_id']}` ({flip.get('role', 'general')}): "
                f"baseline {flip['baseline_passed']}/{flip['baseline_total']} passed, "
                f"candidate {flip['candidate_passed']}/{flip['candidate_total']} passed "
                f"(flips up {flip['flips_up']}, down {flip['flips_down']})"
            )
        behavior = verdict.get("behavior", {})
        if behavior.get("token_delta_total") is not None:
            lines.append(
                f"- Paired token delta over {behavior.get('paired_runs')} run(s): "
                f"{behavior['token_delta_total']:+d}"
            )
        if verdict.get("activation", {}).get("skill_overlay_files"):
            lines.append(
                "- Skill overlay in candidate diff: "
                + ", ".join(verdict["activation"]["skill_overlay_files"][:3])
            )
        lines.append("")
    lines += [
        "## Task matrix",
        "",
        "| Task | " + " | ".join(variants) + " |",
        "|" + "---|" * (len(variants) + 1),
    ]
    for task_id, per_variant in summary.get("task_matrix", {}).items():
        cells = []
        for v in variants:
            statuses = per_variant.get(v, [])
            cells.append(", ".join(statuses) if statuses else "—")
        title = summary.get("tasks", {}).get(task_id, {}).get("title") or task_id
        lines.append(f"| {title} (`{task_id}`) | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## Limitations",
        "",
        "- Unknown cost/token data is reported as unavailable, never as zero.",
        "- Passing tests evidence the configured criteria; they do not prove absolute correctness.",
        "",
    ]
    return "\n".join(lines)


_STATUS_CLASS = {
    "succeeded": "ok",
    "failed": "bad",
    "timeout": "warn",
    "error": "err",
    "budget_exceeded": "warn",
    "running": "warn",
    "pending": "muted",
    "skipped": "muted",
    "cancelled": "muted",
}

_CSS = """
:root{color-scheme:light dark}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;margin:0;background:#0d1117;color:#e6edf3}
main{max-width:1120px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:22px;margin:0 0 4px} .sub{color:#8b949e;font-size:13px;margin-bottom:20px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;margin-bottom:24px}
.card{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:14px 16px}
.card h2{font-size:14px;margin:0 0 8px} .card .row{display:flex;justify-content:space-between;font-size:13px;color:#8b949e;margin:3px 0}
.card .row b{color:#e6edf3;font-weight:600}
table{border-collapse:collapse;width:100%;font-size:13px;margin-bottom:24px}
th,td{border:1px solid #30363d;padding:6px 10px;text-align:left} th{background:#161b22}
.badge{display:inline-block;border-radius:10px;padding:1px 8px;font-size:11px;font-weight:600}
.ok{background:#1a7f37;color:#fff}.bad{background:#b42318;color:#fff}.warn{background:#9e8a00;color:#fff}
.err{background:#8957e5;color:#fff}.muted{background:#484f58;color:#fff}
.note{border-left:3px solid #9e8a00;background:#161b22;padding:8px 12px;font-size:13px;margin-bottom:20px}
pre{background:#161b22;border:1px solid #30363d;border-radius:6px;padding:12px;overflow:auto;font-size:12px;max-height:480px}
h3{font-size:15px;margin:20px 0 8px}
""".strip()


def _esc(value) -> str:
    return html.escape("" if value is None else str(value))


def render_html(summary: dict, state_root: Path | None = None, include_diffs: bool = False) -> str:
    baseline = summary.get("baseline")
    candidate = summary.get("candidate")
    variants = summary.get("variants", {})
    cards = []
    for name, v in variants.items():
        tag = "baseline" if name == baseline else "candidate" if name == candidate else "variant"
        cards.append(
            f'<section class="card"><h2>{_esc(name)} <span class="badge muted">{_esc(tag)}</span></h2>'
            f'<div class="row"><span>Agent</span><b>{_esc(v.get("agent"))}</b></div>'
            f'<div class="row"><span>Model</span><b>{_esc(v.get("model") or "default")}</b></div>'
            f'<div class="row"><span>Success rate</span><b>{_esc(_pct(v.get("success_rate")))} ({_esc(v.get("n_success"))}/{_esc(v.get("n_valid"))} valid)</b></div>'
            f'<div class="row"><span>Median duration</span><b>{_esc(_num(v.get("median_duration_seconds"), "s"))}</b></div>'
            f'<div class="row"><span>Total tokens</span><b>{_esc(_num(v.get("total_tokens")))}</b></div>'
            f'<div class="row"><span>Total cost USD</span><b>{_esc(_num(v.get("total_cost_usd")))}</b></div>'
            "</section>"
        )
    paired = summary.get("paired", {})
    note_html = (
        f'<div class="note">{_esc(paired.get("note"))} Paired tasks: {_esc(paired.get("paired_tasks"))}.</div>'
        if paired.get("note")
        else ""
    )
    if paired.get("diagnosis"):
        note_html += f'<div class="note">Diagnosis: {_esc(paired["diagnosis"])}.</div>'
    stats_html = ""
    if paired.get("test"):
        bits = [f"Paired test: {paired['test']}"]
        if paired.get("p_value") is not None:
            bits.append(f"p = {paired['p_value']}")
        if paired.get("ci95_low_pp") is not None:
            bits.append(f"95% CI [{paired['ci95_low_pp']:+.1f}, {paired['ci95_high_pp']:+.1f}] pp")
        if paired.get("mde_pp") is not None:
            bits.append(f"MDE ≈ {paired['mde_pp']:.1f} pp (80% power, observed task variance)")
        verdict = summary.get("verdict") or {}
        if verdict.get("label"):
            bits.append(f"Skill verdict: {verdict['label']}")
        stats_html = f'<p class="sub">{" · ".join(bits)}</p>'

    matrix_head = "".join(f"<th>{_esc(v)}</th>" for v in variants)
    matrix_rows = []
    for task_id, per_variant in summary.get("task_matrix", {}).items():
        title = summary.get("tasks", {}).get(task_id, {}).get("title") or task_id
        cells = []
        for v in variants:
            statuses = per_variant.get(v, [])
            inner = (
                "".join(
                    f'<span class="badge {_STATUS_CLASS.get(s, "muted")}">{_esc(s)}</span> '
                    for s in statuses
                )
                or "—"
            )
            cells.append(f"<td>{inner}</td>")
        matrix_rows.append(
            f"<tr><td>{_esc(title)}<br><small>{_esc(task_id)}</small></td>{''.join(cells)}</tr>"
        )

    run_rows = "".join(
        "<tr>"
        f"<td>{_esc(r.get('id'))}</td><td>{_esc(r.get('task_id'))}</td><td>{_esc(r.get('variant_name'))}</td>"
        f"<td>{_esc(r.get('repeat_index'))}</td>"
        f'<td><span class="badge {_STATUS_CLASS.get(str(r.get("status")), "muted")}">{_esc(r.get("status"))}</span></td>'
        f"<td>{_esc(_num(r.get('duration_seconds')))}</td>"
        f"<td>{_esc(_num(r.get('total_tokens')))}</td>"
        f"<td>{_esc(_num(r.get('cost_usd')))}</td>"
        "</tr>"
        for r in summary.get("runs", [])
    )

    diffs_html = ""
    if include_diffs and state_root is not None:
        parts = ["<h3>Diffs</h3>"]
        for r in summary.get("runs", []):
            patch_path = (
                Path(state_root)
                / "experiments"
                / summary["experiment_id"]
                / "runs"
                / r.get("run_dir_name", r.get("id", ""))
                / "changes.patch"
            )
            if patch_path.exists():
                text = redact(patch_path.read_text(encoding="utf-8", errors="replace"))[:20000]
                if text.strip():
                    parts.append(
                        f"<h4>{_esc(r.get('id'))} · {_esc(r.get('variant_name'))}</h4><pre>{_esc(text)}</pre>"
                    )
        diffs_html = "\n".join(parts)

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>AgentDiff report — {_esc(summary.get("experiment_id"))}</title>
<style>{_CSS}</style></head>
<body><main>
<h1>AgentDiff report</h1>
<div class="sub">Experiment {_esc(summary.get("experiment_id"))} · {_esc(summary.get("name"))} · runs: {_esc(summary.get("n_runs"))} · baseline: {_esc(baseline)} · candidate: {_esc(candidate)}</div>
{note_html}
{stats_html}
<div class="cards">{"".join(cards)}</div>
<h3>Task matrix</h3>
<table><thead><tr><th>Task</th>{matrix_head}</tr></thead><tbody>{"".join(matrix_rows)}</tbody></table>
<h3>Runs</h3>
<table><thead><tr><th>Run</th><th>Task</th><th>Variant</th><th>Repeat</th><th>Status</th><th>Duration (s)</th><th>Tokens</th><th>Cost USD</th></tr></thead><tbody>{run_rows}</tbody></table>
{diffs_html}
<p class="sub">Generated locally by AgentDiff {_esc(summary.get("agentdiff_version"))}. Unknown metrics are shown as unavailable, never as zero. No external resources are loaded.</p>
</main></body></html>
"""

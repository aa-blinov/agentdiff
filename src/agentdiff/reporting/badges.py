from __future__ import annotations

from xml.sax.saxutils import escape

_COLORS = {"green": "#1a7f37", "yellow": "#9e8a00", "red": "#b42318", "blue": "#007ec6"}


def badge_svg(label: str, value: str, color: str = "#007ec6") -> str:
    """Self-contained local SVG badge (shields-style layout, no network)."""
    label_e = escape(str(label))
    value_e = escape(str(value))
    label_w = max(10 * len(str(label)) + 12, 54)
    value_w = max(9 * len(str(value)) + 12, 48)
    total = label_w + value_w
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total}" height="20" role="img" '
        f'aria-label="{label_e}: {value_e}">'
        f"<title>{label_e}: {value_e}</title>"
        f'<rect width="{label_w}" height="20" fill="#555"/>'
        f'<rect x="{label_w}" width="{value_w}" height="20" fill="{color}"/>'
        f'<text x="{label_w // 2}" y="14" fill="#fff" font-family="Verdana,sans-serif" '
        f'font-size="11" text-anchor="middle">{label_e}</text>'
        f'<text x="{label_w + value_w // 2}" y="14" fill="#fff" font-family="Verdana,sans-serif" '
        f'font-size="11" text-anchor="middle">{value_e}</text>'
        "</svg>"
    )


def render_badge_for_metric(summary: dict, metric: str) -> str:
    variants = summary.get("variants", {})
    candidate = summary.get("candidate")
    baseline = summary.get("baseline")
    if metric == "success_rate":
        rate = variants.get(candidate, {}).get("success_rate") if candidate else None
        if rate is None:
            raise ValueError("metric success_rate unavailable for this experiment")
        pct = round(rate * 100)
        color = (
            _COLORS["green"]
            if rate >= 0.8
            else _COLORS["yellow"]
            if rate >= 0.5
            else _COLORS["red"]
        )
        return badge_svg("agentdiff", f"{pct}% success", color)
    if metric == "fewer_tokens":
        base_tok = variants.get(baseline, {}).get("total_tokens") if baseline else None
        cand_tok = variants.get(candidate, {}).get("total_tokens") if candidate else None
        if not base_tok or cand_tok is None:
            raise ValueError("metric fewer_tokens unavailable: token data missing")
        pct_delta = round((base_tok - cand_tok) / base_tok * 100)
        if pct_delta >= 0:
            return badge_svg("agentdiff", f"{pct_delta}% fewer tokens", _COLORS["green"])
        return badge_svg("agentdiff", f"{abs(pct_delta)}% more tokens", _COLORS["red"])
    if metric == "benchmarked":
        return badge_svg("agentdiff", "benchmarked", _COLORS["blue"])
    raise ValueError(
        f"unknown badge metric {metric!r}; supported: success_rate, fewer_tokens, benchmarked"
    )

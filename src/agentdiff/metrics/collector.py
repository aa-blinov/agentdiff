from __future__ import annotations

from agentdiff.domain.models import TokenUsage
from agentdiff.events.model import AgentEvent

_TOKEN_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cached_input_tokens",
    "cache_creation_tokens",
    "reasoning_tokens",
)


def usage_from_payload(payload: dict) -> TokenUsage | None:
    if not payload:
        return None
    # Accept several provider shapes: our canonical names, plus common aliases.
    mapping = {
        "input_tokens": payload.get("input_tokens", payload.get("input", 0)),
        "output_tokens": payload.get("output_tokens", payload.get("output", 0)),
        "cached_input_tokens": payload.get("cached_input_tokens", payload.get("cached", 0)),
        "cache_creation_tokens": payload.get("cache_creation_tokens", 0),
        "reasoning_tokens": payload.get("reasoning_tokens", payload.get("reasoning", 0)),
    }

    def _num(v) -> int:
        return int(v) if isinstance(v, (int, float)) else 0

    if not any(isinstance(v, (int, float)) and v for v in mapping.values()):
        return None
    return TokenUsage(**{k: _num(v) for k, v in mapping.items()})


def collect_usages(events: list[AgentEvent]) -> tuple[list[TokenUsage], bool]:
    """Return (usages, cumulative). Cumulative if any token_usage payload says so."""
    usages: list[TokenUsage] = []
    cumulative = False
    for e in events:
        if e.event_type != "token_usage":
            continue
        if e.payload.get("cumulative"):
            cumulative = True
        u = usage_from_payload(e.payload)
        if u is not None:
            usages.append(u)
    return usages, cumulative


def aggregate_tokens(usages: list[TokenUsage], cumulative: bool = False) -> TokenUsage:
    if not usages:
        return TokenUsage()
    if cumulative:
        return TokenUsage(**{f: max(getattr(u, f) for u in usages) for f in _TOKEN_FIELDS})
    return TokenUsage(**{f: sum(getattr(u, f) for u in usages) for f in _TOKEN_FIELDS})


def reported_cost_usd(events) -> float | None:
    """Sum of per-step reported costs (e.g. OpenCode step_finish cost), or None."""
    total = 0.0
    found = False
    for e in events:
        value = (e.payload or {}).get("cost_usd_reported")
        if isinstance(value, (int, float)):
            total += float(value)
            found = True
    return round(total, 6) if found else None


def estimate_cost_usd(usage: TokenUsage, model: str | None, prices: dict | None) -> float | None:
    """Estimated API-equivalent cost, or None when the price is unknown (never faked as 0)."""
    if not prices or not model or model not in prices:
        return None
    p = prices[model]
    per_m = 1_000_000
    cost = (
        usage.input_tokens * float(p.get("input_per_mtok", 0)) / per_m
        + usage.output_tokens * float(p.get("output_per_mtok", 0)) / per_m
        + usage.cached_input_tokens
        * float(p.get("cached_per_mtok", p.get("input_per_mtok", 0)))
        / per_m
        + usage.cache_creation_tokens
        * float(p.get("cache_creation_per_mtok", p.get("input_per_mtok", 0)))
        / per_m
        + usage.reasoning_tokens
        * float(p.get("reasoning_per_mtok", p.get("output_per_mtok", 0)))
        / per_m
    )
    return round(cost, 6)

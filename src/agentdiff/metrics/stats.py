from __future__ import annotations

import math
import statistics

from agentdiff.domain.models import RunStatus

INVALID_STATUSES = {RunStatus.ERROR.value, RunStatus.CANCELLED.value, RunStatus.SKIPPED.value}
MIN_PAIRED_TASKS = 3


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def _median(values: list[float]) -> float | None:
    return float(statistics.median(values)) if values else None


def _p95(values: list[float]) -> float | None:
    if len(values) < 5:
        return None
    s = sorted(values)
    idx = math.ceil(0.95 * len(s)) - 1
    return float(s[max(0, idx)])


def summarize_variant(runs: list[dict]) -> dict:
    n = len(runs)
    valid = [r for r in runs if r.get("status") not in INVALID_STATUSES]
    successes = [r for r in valid if r.get("status") == RunStatus.SUCCEEDED.value]
    durations = [
        float(r["duration_seconds"]) for r in valid if r.get("duration_seconds") is not None
    ]
    known_costs = [float(r["cost_usd"]) for r in valid if r.get("cost_usd") is not None]
    token_totals = [
        r["tokens"]["total"]
        for r in valid
        if r.get("tokens") and r["tokens"].get("total") is not None
    ]
    sr = (len(successes) / len(valid)) if valid else None
    lo, hi = wilson_interval(len(successes), len(valid))
    return {
        "n": n,
        "n_valid": len(valid),
        "n_invalid": n - len(valid),
        "n_success": len(successes),
        "n_timeout": sum(1 for r in valid if r.get("status") == RunStatus.TIMEOUT.value),
        "success_rate": sr,
        "success_rate_ci95": [lo, hi] if valid else None,
        "median_duration_seconds": _median(durations),
        "p95_duration_seconds": _p95(durations),
        "mean_duration_seconds": (sum(durations) / len(durations)) if durations else None,
        "total_tokens": sum(token_totals) if token_totals else None,
        "tokens_known_runs": len(token_totals),
        "total_cost_usd": (round(sum(known_costs), 6) if known_costs else None),
        "cost_known_runs": len(known_costs),
        "cost_per_success_usd": (
            round(sum(known_costs) / len(successes), 6) if known_costs and successes else None
        ),
    }


def paired_success_delta(baseline: dict[str, list[bool]], candidate: dict[str, list[bool]]) -> dict:
    common = sorted(set(baseline) & set(candidate))
    deltas = []
    for t in common:
        b = sum(baseline[t]) / len(baseline[t]) if baseline[t] else 0.0
        c = sum(candidate[t]) / len(candidate[t]) if candidate[t] else 0.0
        deltas.append((c - b) * 100.0)
    if not deltas:
        return {
            "delta_success_rate_pp": None,
            "paired_tasks": 0,
            "sufficient": False,
            "note": "Insufficient evidence to establish a reliable improvement.",
        }
    sufficient = len(common) >= MIN_PAIRED_TASKS
    return {
        "delta_success_rate_pp": round(sum(deltas) / len(deltas), 4),
        "paired_tasks": len(common),
        "sufficient": sufficient,
        "note": (
            "" if sufficient else "Insufficient evidence to establish a reliable improvement."
        ),
    }

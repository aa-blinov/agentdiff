from __future__ import annotations

import math
import random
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
    lo = max(0.0, center - half)
    hi = min(1.0, center + half)
    if successes == 0:
        lo = 0.0  # avoid a positive float residue above the true 0 bound
    if successes == n:
        hi = 1.0
    return (lo, hi)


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


def _binom_pmf(n: int, k: int) -> float:
    return math.comb(n, k) / 2**n


def mcnemar_exact(discordant_candidate_only: int, discordant_baseline_only: int) -> float:
    """Two-sided exact McNemar test for paired binary outcomes (Dietterich 1998).

    Uses the exact binomial rather than the chi-square approximation, which is
    unreliable for the small paired samples this harness actually sees.
    """
    n = discordant_candidate_only + discordant_baseline_only
    if n == 0:
        return 1.0
    k = min(discordant_candidate_only, discordant_baseline_only)
    p = 2.0 * sum(_binom_pmf(n, i) for i in range(k + 1))
    return min(1.0, p)


def paired_bootstrap_ci(
    baseline: dict[str, list[bool]],
    candidate: dict[str, list[bool]],
    n_resamples: int = 2000,
    seed: int = 0,
    level: float = 0.95,
) -> tuple[float, float, float] | None:
    """Percentile bootstrap CI for the paired success-rate delta, in points.

    Resampling is over tasks, so the interval reflects task-to-task variation
    rather than pretending runs are independent (Efron & Tibshirani 1993).
    """
    common = sorted(set(baseline) & set(candidate))
    if not common:
        return None
    deltas = []
    for task in common:
        b = sum(baseline[task]) / len(baseline[task]) if baseline[task] else 0.0
        c = sum(candidate[task]) / len(candidate[task]) if candidate[task] else 0.0
        deltas.append((c - b) * 100.0)
    rng = random.Random(seed)
    means = []
    for _ in range(n_resamples):
        sample = [deltas[rng.randrange(len(deltas))] for _ in deltas]
        means.append(sum(sample) / len(sample))
    means.sort()
    alpha = (1.0 - level) / 2.0
    lo = means[int(alpha * len(means))]
    hi = means[min(len(means) - 1, int((1.0 - alpha) * len(means)))]
    mid = sum(deltas) / len(deltas)
    return (round(lo, 4), round(hi, 4), round(mid, 4))


def holm_adjust(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni step-down correction, preserving the input order."""
    m = len(p_values)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        value = min(1.0, p_values[idx] * (m - rank))
        running = max(running, value)
        adjusted[idx] = running
    return adjusted


def risk_difference(
    candidate_successes: int, candidate_n: int, baseline_successes: int, baseline_n: int
) -> float | None:
    if candidate_n == 0 or baseline_n == 0:
        return None
    return round(candidate_successes / candidate_n - baseline_successes / baseline_n, 6)


def mde_pp_from_deltas(deltas_pp: list[float]) -> float | None:
    """Minimum detectable effect (percentage points) for this paired design.

    Normal approximation at alpha=0.05 (two-sided) and power 0.8, using the
    observed SD of per-task success-rate deltas (Miller, arXiv:2411.00640):
    MDE = (z_{0.975} + z_{0.8}) * SD(delta) / sqrt(n_tasks). This is a
    pilot-style diagnostic from the observed task variance, not proof of
    power for the completed experiment. None when it cannot be estimated
    (fewer than 2 paired tasks, or zero observed variance).
    """
    if len(deltas_pp) < 2:
        return None
    sd = statistics.stdev(deltas_pp)
    if sd == 0:
        return None
    return round((1.96 + 0.8416212336) * sd / math.sqrt(len(deltas_pp)), 4)


def planning_mde_pp(n_tasks: int, sd_pp: float = 50.0) -> float | None:
    """Conservative planning MDE (pp) before any runs, for design checks.

    Uses the same normal approximation as mde_pp_from_deltas but with an
    assumed per-task delta SD (default 50pp, a deliberately pessimistic
    planning value; Miller, arXiv:2411.00640). Repeats are not counted as
    tasks: between-task variance dominates once repeats per task grow.
    This bounds what a design could detect; it is not a power guarantee.
    """
    if n_tasks < 1 or sd_pp <= 0:
        return None
    return round((1.96 + 0.8416212336) * sd_pp / math.sqrt(n_tasks), 4)


def summarise_pairing(
    baseline: dict[str, list[bool]],
    candidate: dict[str, list[bool]],
    n_resamples: int = 2000,
    seed: int = 0,
) -> dict:
    """Paired analysis with the test appropriate to the design.

    One valid run per task per variant allows the exact McNemar test on discordant
    pairs. With repeats, task success rates are compared and the delta gets a
    bootstrap interval; pooling repeats as independent pairs would overstate n.
    """
    common = sorted(set(baseline) & set(candidate))
    single_run = bool(common) and all(
        len(baseline[t]) == 1 and len(candidate[t]) == 1 for t in common
    )
    out: dict = {
        "paired_tasks": len(common),
        "n_runs_paired": sum(len(baseline[t]) for t in common),
        "test": None,
        "p_value": None,
        "delta_pp": None,
        "ci95_low_pp": None,
        "ci95_high_pp": None,
        "discordant_candidate_only": None,
        "discordant_baseline_only": None,
        "risk_difference": None,
        "mde_pp": None,
        "baseline_rate": None,
        "candidate_rate": None,
        "informative": False,
        "diagnosis": "",
        "sufficient": len(common) >= MIN_PAIRED_TASKS,
        "note": "",
    }
    if not common:
        out["note"] = "Insufficient evidence to establish a reliable improvement."
        out["diagnosis"] = "no paired tasks with valid runs in both variants"
        return out

    b = sum(1 for t in common if not baseline[t][0] and candidate[t][0]) if single_run else None
    c = sum(1 for t in common if baseline[t][0] and not candidate[t][0]) if single_run else None
    if single_run:
        out["test"] = "mcnemar_exact"
        out["discordant_candidate_only"] = b
        out["discordant_baseline_only"] = c
        out["p_value"] = round(mcnemar_exact(b or 0, c or 0), 6)
        deltas = [
            ((1.0 if candidate[t][0] else 0.0) - (1.0 if baseline[t][0] else 0.0)) * 100.0
            for t in common
        ]
        out["delta_pp"] = round(sum(deltas) / len(deltas), 4)
        ci = paired_bootstrap_ci(baseline, candidate, n_resamples=n_resamples, seed=seed)
        if ci:
            out["ci95_low_pp"], out["ci95_high_pp"], _ = ci
    else:
        out["test"] = "paired_bootstrap"
        ci = paired_bootstrap_ci(baseline, candidate, n_resamples=n_resamples, seed=seed)
        if ci:
            out["ci95_low_pp"], out["ci95_high_pp"], out["delta_pp"] = ci

    task_deltas_pp = [
        (
            (sum(candidate[t]) / len(candidate[t]) if candidate[t] else 0.0)
            - (sum(baseline[t]) / len(baseline[t]) if baseline[t] else 0.0)
        )
        * 100.0
        for t in common
    ]
    out["mde_pp"] = mde_pp_from_deltas(task_deltas_pp)

    base_succ = sum(sum(1 for v in baseline[t] if v) for t in common)
    base_n = sum(len(baseline[t]) for t in common)
    cand_succ = sum(sum(1 for v in candidate[t] if v) for t in common)
    cand_n = sum(len(candidate[t]) for t in common)
    out["risk_difference"] = risk_difference(cand_succ, cand_n, base_succ, base_n)
    out["baseline_rate"] = round(base_succ / base_n, 6) if base_n else None
    out["candidate_rate"] = round(cand_succ / cand_n, 6) if cand_n else None
    if out["baseline_rate"] is not None and out["baseline_rate"] >= 1.0:
        # Ceiling first: even a large-n set at 100% baseline cannot show gains.
        out["diagnosis"] = (
            "ceiling effect: baseline passes every paired task, so this task set "
            "cannot show an improvement (only a regression)"
        )
    elif not out["sufficient"]:
        out["diagnosis"] = "fewer than 3 paired tasks"
    elif out["baseline_rate"] is not None and out["baseline_rate"] <= 0.0:
        out["informative"] = True
        out["diagnosis"] = (
            "floor effect: baseline passes no paired task, so only an improvement "
            "can be measured on this set"
        )
    else:
        out["informative"] = True
    if not out["sufficient"]:
        out["note"] = "Insufficient evidence to establish a reliable improvement."
    return out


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

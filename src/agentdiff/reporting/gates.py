from __future__ import annotations

_METRIC_ALIASES = {
    "estimated_cost_usd": "total_cost_usd",
    "cost_usd": "total_cost_usd",
}


def _metric_value(summary: dict, variant: str | None, metric: str):
    if variant is None:
        return None
    key = _METRIC_ALIASES.get(metric, metric)
    v = summary.get("variants", {}).get(variant, {})
    return v.get(key)


def evaluate_gates(summary: dict, gates: list[dict]) -> list[dict]:
    """Evaluate quality gates (TZ §7/US-07). Unknown data fails the gate loudly
    instead of silently passing."""
    results: list[dict] = []
    baseline_name = summary.get("baseline")
    candidate_name = summary.get("candidate")
    for gate in gates or []:
        metric = gate.get("metric", "")
        relative_to = gate.get("relative_to", "baseline") or baseline_name
        if relative_to not in summary.get("variants", {}):
            results.append(
                {
                    "metric": metric,
                    "relative_to": relative_to,
                    "passed": False,
                    "detail": f"unknown baseline variant {relative_to!r}",
                    "actual": None,
                }
            )
            continue
        targets = [v for v in summary["variants"] if v != relative_to]
        if not targets:
            targets = [candidate_name] if candidate_name else []
        all_passed = True
        details: list[str] = []
        actuals: dict = {}
        for cand in targets:
            if gate.get("min_delta_percentage_points") is not None and metric == "success_rate":
                base = _metric_value(summary, relative_to, metric)
                val = _metric_value(summary, cand, metric)
                if base is None or val is None:
                    all_passed = False
                    details.append(f"{cand}: success_rate unknown")
                    continue
                delta_pp = (val - base) * 100.0
                actuals[cand] = round(delta_pp, 4)
                ok = delta_pp >= float(gate["min_delta_percentage_points"])
                all_passed = all_passed and ok
                details.append(
                    f"{cand}: delta {delta_pp:+.1f}pp (required >= {gate['min_delta_percentage_points']})"
                )
            elif gate.get("max_ratio") is not None:
                base = _metric_value(summary, relative_to, metric)
                val = _metric_value(summary, cand, metric)
                if base is None or val is None:
                    all_passed = False
                    details.append(
                        f"{cand}: {metric} unknown for baseline or candidate; cannot verify ratio gate"
                    )
                    continue
                if base == 0:
                    ok = val == 0
                    details.append(f"{cand}: baseline is 0, candidate {val}")
                    all_passed = all_passed and ok
                    actuals[cand] = None
                    continue
                ratio = val / base
                actuals[cand] = round(ratio, 4)
                ok = ratio <= float(gate["max_ratio"])
                all_passed = all_passed and ok
                details.append(f"{cand}: ratio {ratio:.3f} (required <= {gate['max_ratio']})")
            else:
                all_passed = False
                details.append(f"{cand}: gate has no threshold")
        results.append(
            {
                "metric": metric,
                "relative_to": relative_to,
                "passed": bool(all_passed and details),
                "detail": "; ".join(details) if details else "no candidate variant",
                "actual": actuals,
            }
        )
    return results


def gates_passed(results: list[dict]) -> bool:
    return all(r.get("passed") for r in results)

from __future__ import annotations

_SKILL_OVERLAY_PREFIXES = (".agentdiff/skills/", ".agents/skills/")


def _is_skill_overlay(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in _SKILL_OVERLAY_PREFIXES)


def build_skill_verdict(summary: dict) -> dict:
    """One unambiguous, evidence-backed verdict for a skill comparison.

    The verdict classifies the *measurement*, not the skill's reputation:
    ceiling/insufficient states are reported as unmeasured instead of being
    dressed up as a zero effect. Evidence fields show why: per-criterion
    pass flips between paired baseline/candidate runs, skill overlay files
    actually present in candidate diffs, and paired token/time deltas.
    """
    baseline_name = summary.get("baseline")
    candidate_name = summary.get("candidate")
    paired = summary.get("paired", {}) or {}
    runs = summary.get("runs", []) or []
    variants = summary.get("variants", {}) or {}

    base_runs = [r for r in runs if r.get("variant_name") == baseline_name]
    cand_runs = [r for r in runs if r.get("variant_name") == candidate_name]

    # Per-criterion flips across paired (task, repeat) runs.
    def by_pair(run_list):
        return {
            (r.get("task_id"), r.get("repeat_index")): r
            for r in run_list
            if r.get("status") not in ("error", "cancelled", "skipped")
        }

    base_by_pair = by_pair(base_runs)
    cand_by_pair = by_pair(cand_runs)
    flips: dict[str, dict] = {}
    for key in sorted(set(base_by_pair) & set(cand_by_pair), key=lambda k: (str(k[0]), str(k[1]))):
        base_checks = {c.get("id"): c for c in base_by_pair[key].get("checks", [])}
        cand_checks = {c.get("id"): c for c in cand_by_pair[key].get("checks", [])}
        for cid in sorted(set(base_checks) | set(cand_checks)):
            entry = flips.setdefault(
                cid,
                {
                    "check_id": cid,
                    "role": (cand_checks.get(cid) or base_checks.get(cid) or {}).get(
                        "role", "general"
                    ),
                    "baseline_passed": 0,
                    "baseline_total": 0,
                    "candidate_passed": 0,
                    "candidate_total": 0,
                    "flips_up": 0,
                    "flips_down": 0,
                },
            )
            b = base_checks.get(cid)
            c = cand_checks.get(cid)
            if b is not None:
                entry["baseline_total"] += 1
                entry["baseline_passed"] += 1 if b.get("passed") else 0
            if c is not None:
                entry["candidate_total"] += 1
                entry["candidate_passed"] += 1 if c.get("passed") else 0
            if b is not None and c is not None:
                if not b.get("passed") and c.get("passed"):
                    entry["flips_up"] += 1
                elif b.get("passed") and not c.get("passed"):
                    entry["flips_down"] += 1

    # Activation evidence: skill files actually delivered into candidate runs.
    skill_overlay_files = sorted(
        {f for r in cand_runs for f in (r.get("files_changed") or []) if _is_skill_overlay(str(f))}
    )
    skills_configured = list((variants.get(candidate_name) or {}).get("skills") or [])

    # Behavioural deltas over paired runs.
    token_delta_total: int | None = None
    duration_delta_total: float | None = None
    paired_count = 0
    for key in set(base_by_pair) & set(cand_by_pair):
        paired_count += 1
        b, c = base_by_pair[key], cand_by_pair[key]
        if b.get("total_tokens") is not None and c.get("total_tokens") is not None:
            token_delta_total = (
                (token_delta_total or 0) + int(c["total_tokens"]) - int(b["total_tokens"])
            )
        if b.get("duration_seconds") is not None and c.get("duration_seconds") is not None:
            duration_delta_total = (
                (duration_delta_total or 0.0)
                + float(c["duration_seconds"])
                - float(b["duration_seconds"])
            )
    base_files = {str(f) for r in base_runs for f in (r.get("files_changed") or [])}
    cand_files = {str(f) for r in cand_runs for f in (r.get("files_changed") or [])}
    candidate_only_files = sorted(f for f in cand_files - base_files if not _is_skill_overlay(f))
    baseline_only_files = sorted(base_files - cand_files)

    delta_pp = paired.get("delta_pp")
    ci_low = paired.get("ci95_low_pp")
    ci_high = paired.get("ci95_high_pp")
    p_value = paired.get("p_value")
    baseline_rate = paired.get("baseline_rate")

    reasons: list[str] = []
    if baseline_rate is not None and baseline_rate >= 1.0:
        verdict, label = "unmeasured_ceiling", "UNMEASURED (ceiling effect)"
        reasons.append(
            "baseline passes every paired task, so this set cannot show an "
            "improvement; only a regression would be visible"
        )
    elif not paired.get("sufficient", False):
        verdict, label = "insufficient_evidence", "INSUFFICIENT EVIDENCE"
        reasons.append(
            f"only {paired.get('paired_tasks')} paired task(s); below the "
            "3-task floor no verdict is issued"
        )
    elif delta_pp is None:
        verdict, label = "unmeasured", "UNMEASURED"
        reasons.append("no paired delta could be computed from valid runs")
    elif (ci_low is not None and ci_low > 0) or (
        ci_low is None and p_value is not None and p_value < 0.05 and delta_pp > 0
    ):
        verdict, label = "helps", "HELPS"
        reasons.append(f"paired success delta {delta_pp:+.1f} pp with interval entirely above zero")
    elif (ci_high is not None and ci_high < 0) or (
        ci_high is None and p_value is not None and p_value < 0.05 and delta_pp < 0
    ):
        verdict, label = "hurts", "HURTS"
        reasons.append(f"paired success delta {delta_pp:+.1f} pp with interval entirely below zero")
    else:
        verdict, label = "no_reliable_effect", "NO RELIABLE EFFECT"
        reasons.append(
            f"paired success delta {delta_pp:+.1f} pp is not separated from zero "
            "by its interval; this is absence of evidence, not proof of no effect"
        )
    if paired.get("diagnosis"):
        reasons.append(str(paired["diagnosis"]))
    if skill_overlay_files:
        reasons.append(
            f"skill overlay present in candidate diffs: {', '.join(skill_overlay_files[:3])}"
            + (" ..." if len(skill_overlay_files) > 3 else "")
        )
    elif skills_configured:
        reasons.append(
            "skills configured but no skill overlay files in candidate diffs "
            "(profile provisioning may apply; workspace overlay not seen)"
        )

    return {
        "verdict": verdict,
        "label": label,
        "reasons": reasons,
        "activation": {
            "skills_configured": skills_configured,
            "skill_overlay_files": skill_overlay_files,
        },
        "criteria_flips": [flips[k] for k in sorted(flips)],
        "behavior": {
            "paired_runs": paired_count,
            "token_delta_total": token_delta_total,
            "duration_delta_total_s": (
                round(duration_delta_total, 3) if duration_delta_total is not None else None
            ),
            "candidate_only_files": candidate_only_files,
            "baseline_only_files": baseline_only_files,
        },
        "paired": {
            "delta_pp": delta_pp,
            "ci95_low_pp": ci_low,
            "ci95_high_pp": ci_high,
            "baseline_rate": baseline_rate,
            "candidate_rate": paired.get("candidate_rate"),
            "paired_tasks": paired.get("paired_tasks"),
            "mde_pp": paired.get("mde_pp"),
        },
    }

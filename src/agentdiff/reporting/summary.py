from __future__ import annotations

import json
from pathlib import Path

from agentdiff.metrics.stats import INVALID_STATUSES, summarise_pairing, summarize_variant
from agentdiff.orchestrator.engine import experiment_dir, load_manifest
from agentdiff.reporting.verdict import build_skill_verdict
from agentdiff.storage.repository import Repository


def build_summary(state_root: Path, exp_id: str) -> dict:
    state_root = Path(state_root)
    manifest = load_manifest(state_root, exp_id)
    cfg = manifest.get("config", {})
    store = Repository(state_root / "state.db")
    runs = store.get_runs(exp_id)

    variants: dict[str, dict] = {}
    by_variant: dict[str, list[dict]] = {}
    for run in runs:
        by_variant.setdefault(run["variant_name"], []).append(run)
    for name, vruns in by_variant.items():
        s = summarize_variant(vruns)
        vcfg = cfg.get("variants", {}).get(name, {})
        s = {
            **s,
            "agent": vcfg.get("agent"),
            "model": vcfg.get("model"),
            "skills": vcfg.get("skills", []),
            "mcp_servers": vcfg.get("mcp_servers", []),
        }
        variants[name] = s

    variant_names = list(cfg.get("variants", {}).keys()) or list(by_variant)
    baseline = (
        "baseline" if "baseline" in variant_names else (variant_names[0] if variant_names else None)
    )
    candidate = (
        "candidate"
        if "candidate" in variant_names
        else (next((v for v in variant_names if v != baseline), baseline))
    )

    def success_lists(variant: str | None) -> dict[str, list[bool]]:
        out: dict[str, list[bool]] = {}
        for r in by_variant.get(variant or "", []):
            if r.get("status") in INVALID_STATUSES:
                continue
            out.setdefault(r["task_id"], []).append(r.get("status") == "succeeded")
        return out

    paired = summarise_pairing(success_lists(baseline), success_lists(candidate))
    paired["delta_success_rate_pp"] = paired.get("delta_pp")

    task_matrix: dict[str, dict[str, list[str]]] = {}
    for run in runs:
        task_matrix.setdefault(run["task_id"], {}).setdefault(run["variant_name"], []).append(
            run["status"]
        )
    for per_variant in task_matrix.values():
        for v in variant_names:
            per_variant.setdefault(v, [])

    tasks_meta = {
        t.get("id"): {"id": t.get("id"), "title": t.get("title"), "category": t.get("category")}
        for t in cfg.get("tasks", [])
        if isinstance(t, dict)
    }

    run_rows = []
    for run in runs:
        row = {
            "id": run["id"],
            "task_id": run["task_id"],
            "variant_name": run["variant_name"],
            "repeat_index": run.get("repeat_index"),
            "status": run["status"],
            "duration_seconds": run.get("duration_seconds"),
            "agent_duration_seconds": run.get("agent_duration_seconds"),
            "total_tokens": run.get("total_tokens"),
            "tokens": run.get("tokens"),
            "cost_usd": run.get("cost_usd"),
            "cost_source": run.get("cost_source"),
            "model": run.get("model"),
            "agent_version": run.get("agent_version"),
            "error_message": run.get("error_message"),
            "run_dir_name": Path(run["run_dir"]).name if run.get("run_dir") else run["id"],
        }
        # best-effort extras (changed files, checks) from persisted metadata
        meta_path = Path(run["run_dir"]) / "metadata.json" if run.get("run_dir") else None
        if meta_path is not None and meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                row["files_changed"] = meta.get("metrics", {}).get("files_changed", [])
                row["lines_added"] = meta.get("metrics", {}).get("lines_added")
                row["lines_removed"] = meta.get("metrics", {}).get("lines_removed")
                row["checks"] = [
                    {
                        "id": c.get("id"),
                        "passed": c.get("passed"),
                        "required": c.get("required"),
                        "role": c.get("role", "general"),
                    }
                    for c in meta.get("checks", [])
                ]
            except Exception:
                row["files_changed"] = []
                row["checks"] = []
        run_rows.append(row)

    gates_config = (
        cfg.get("evaluation", {}).get("gates", [])
        if isinstance(cfg.get("evaluation"), dict)
        else []
    )
    exp_row = store.get_experiment(exp_id) or {}
    verdict = build_skill_verdict(
        {
            "baseline": baseline,
            "candidate": candidate,
            "variants": variants,
            "paired": paired,
            "runs": run_rows,
        }
    )
    return {
        "experiment_id": exp_id,
        "name": cfg.get("benchmark", {}).get("name"),
        "created_at": manifest.get("created_at"),
        "status": exp_row.get("status"),
        "agentdiff_version": manifest.get("agentdiff_version"),
        "baseline": baseline,
        "candidate": candidate,
        "variants": variants,
        "paired": paired,
        "verdict": verdict,
        "task_matrix": task_matrix,
        "tasks": tasks_meta,
        "runs": run_rows,
        "n_runs": len(runs),
        "gates_config": gates_config,
        "adapters": manifest.get("adapters", {}),
        "source": manifest.get("source", {}),
        "experiment_dir": str(experiment_dir(state_root, exp_id)),
    }

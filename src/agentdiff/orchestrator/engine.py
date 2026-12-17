from __future__ import annotations

import asyncio
import json
import os
import secrets
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from agentdiff import __version__
from agentdiff.agents.base import (
    AgentExecutionError,
    AgentNotInstalledError,
    AgentTimeoutError,
    RunContext,
    UnsupportedCapabilityError,
    get_adapter,
    validate_variant_capabilities,
)
from agentdiff.config.schema import BenchmarkConfig, expand_env, plan_matrix
from agentdiff.domain.models import AgentVariant, PlanEntry, RunStatus
from agentdiff.evaluation.engine import checks_passed, evaluate_workspace
from agentdiff.events.model import EventWriter, read_events
from agentdiff.metrics.collector import (
    aggregate_tokens,
    collect_usages,
    estimate_cost_usd,
    reported_cost_usd,
)
from agentdiff.metrics.stats import planning_mde_pp
from agentdiff.orchestrator.budget import BudgetTracker
from agentdiff.sandbox.workspace import (
    capture_diff,
    is_test_path,
    overlay_files,
    prepare_workspace,
    remove_tree,
    restore_test_files,
)
from agentdiff.security.redact import redact, redact_obj
from agentdiff.storage.repository import Repository, utc_now

if TYPE_CHECKING:
    from agentdiff.sandbox.runner import DockerRunner

TERMINAL_STATUSES = {
    RunStatus.SUCCEEDED.value,
    RunStatus.FAILED.value,
    RunStatus.TIMEOUT.value,
    RunStatus.ERROR.value,
    RunStatus.BUDGET_EXCEEDED.value,
}


def new_experiment_id(now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    return f"exp_{now:%Y%m%d_%H%M%S}_{secrets.token_hex(3)}"


def experiment_dir(state_root: Path, exp_id: str) -> Path:
    return Path(state_root) / "experiments" / exp_id


def _resolve(project_root: Path, value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else (project_root / p)


def diff_stats(patch: str) -> tuple[int, int, int]:
    added = removed = 0
    for line in patch.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return added, removed, len(patch.encode("utf-8", errors="replace"))


def _manifest_config(cfg: BenchmarkConfig) -> dict:
    """Config dump safe to persist: literal secrets redacted; values that came
    from the process environment are stored back as ${VAR} placeholders."""
    data = cfg.model_dump()
    redacted = redact_obj(data)
    for name, variant in cfg.variants.items():
        for key, value in (variant.env or {}).items():
            if os.environ.get(key) == value:
                redacted["variants"][name]["env"][key] = "${" + key + "}"
            else:
                redacted["variants"][name]["env"][key] = "[REDACTED]"
    return redacted


def config_from_manifest(manifest: dict) -> BenchmarkConfig:
    expanded = expand_env(json.dumps(manifest["config"]))
    return BenchmarkConfig.model_validate(json.loads(expanded))


def load_manifest(state_root: Path, exp_id: str) -> dict:
    path = experiment_dir(state_root, exp_id) / "manifest.json"
    if not path.exists():
        raise FileNotFoundError(f"experiment manifest not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _base_commit_sha(source: Path, ref: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(source), "rev-parse", f"{ref}^{{commit}}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        return proc.stdout.strip() if proc.returncode == 0 else None
    except Exception:
        return None


def build_runner(
    cfg: BenchmarkConfig,
    workspace: Path,
    variant,
    profile_dir: Path | None = None,
) -> DockerRunner:
    """Build the per-run Docker runner. Agents never run on the host."""
    from agentdiff.sandbox.runner import DockerRunner

    return DockerRunner(
        image=cfg.sandbox.image or "",
        workspace=workspace,
        network_mode=cfg.sandbox.network_mode,
        cpus=cfg.sandbox.cpus,
        memory=cfg.sandbox.memory,
        env=dict(variant.env or {}),
        user=cfg.sandbox.user,
        profile_dir=profile_dir,
        home=cfg.sandbox.home,
    )


def _provision_profile(
    cfg: BenchmarkConfig,
    profile_dir: Path,
    variant,
    source: Path,
) -> list[str]:
    """Fill a fresh profile home: variant skills under .agents/skills/<name>/
    (when provisioning is on) plus explicit profile_files (auth forwarding).

    Returns the provisioned skill names. Destinations are validated by
    overlay_files, which refuses to escape the profile root.
    """
    provisioned: list[str] = []
    if cfg.execution.provision_skills_to_profile:
        for skill in variant.skills:
            skill_path = _resolve(source, skill)
            if skill_path.is_file():
                dest = f".agents/skills/{skill_path.parent.name}/{skill_path.name}"
            else:
                dest = f".agents/skills/{skill_path.name}"
            overlay_files(profile_dir, {dest: str(skill_path)})
            provisioned.append(skill_path.name if skill_path.is_dir() else skill_path.parent.name)
    if variant.profile_files:
        overlay_files(
            profile_dir,
            {d: str(_resolve(source, s)) for d, s in variant.profile_files.items()},
        )
    return provisioned


def _run_setup_commands(
    workspace: Path,
    commands: list[str],
    timeout: int,
    runner,
) -> tuple[float, str | None]:
    started = time.time()
    for cmd in commands:
        result = runner.run_shell(cmd, workspace, timeout, None)
        if result.timed_out:
            return round(time.time() - started, 3), f"setup command timed out: {cmd}"
        if result.returncode != 0:
            return (
                round(time.time() - started, 3),
                f"setup command failed ({cmd}): {result.output[-1000:]}",
            )
    return round(time.time() - started, 3), None


def _execute_one(
    entry: PlanEntry,
    plan_index: int,
    cfg: BenchmarkConfig,
    source: Path,
    exp_dir: Path,
    store: Repository,
    exp_id: str,
    prices: dict | None,
    keep_workspace: bool,
) -> dict:
    task = next(t for t in cfg.tasks if t.id == entry.task_id)
    variant = cfg.variants[entry.variant_name]
    adapter = get_adapter(variant.agent)
    caps = adapter.capabilities()
    try:
        detection = adapter.detect()
    except Exception:
        detection = None
    run_id = f"run_{plan_index:03d}"
    run_dir = exp_dir / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    workspace = run_dir / "workspace"
    timeout = task.timeout_seconds or cfg.execution.timeout_seconds
    started_at = utc_now()
    wall_start = time.time()
    record: dict = {
        "experiment_id": exp_id,
        "id": run_id,
        "plan_index": plan_index,
        "task_id": entry.task_id,
        "variant_name": entry.variant_name,
        "repeat_index": entry.repeat,
        "status": RunStatus.RUNNING.value,
        "model": variant.model,
        "agent_version": getattr(detection, "version", None),
        "duration_seconds": None,
        "agent_duration_seconds": None,
        "setup_duration_seconds": None,
        "evaluation_duration_seconds": None,
        "total_tokens": None,
        "tokens": None,
        "cost_usd": None,
        "cost_source": "unavailable",
        "error_message": None,
        "started_at": started_at,
        "finished_at": None,
        "run_dir": str(run_dir),
    }
    store.upsert_run(record)

    status: str | None = None
    evaluation_failed = False
    error_message: str | None = None
    checks: list = []
    setup_seconds = 0.0
    eval_seconds = 0.0
    agent_seconds: float | None = None
    patch = ""
    workspace_info: dict = {}
    profile_dir: Path | None = None
    env_extra = dict(variant.env or {})
    writer = EventWriter(run_dir / "events.jsonl", run_id)
    try:
        from agentdiff.events.model import AgentEvent

        writer.write(
            AgentEvent(
                event_type="run_started",
                source="agentdiff",
                payload={
                    "task": entry.task_id,
                    "variant": entry.variant_name,
                    "repeat": entry.repeat,
                },
            )
        )
        # --- sandbox preparation (failure here is NOT the agent's fault) ---
        runner = None
        try:
            workspace_info = prepare_workspace(source, workspace, base_commit=task.base_commit)
            want_profile = cfg.execution.provision_skills_to_profile or bool(variant.profile_files)
            if want_profile:
                # Fresh per-run profile: empty, then provisioned with exactly
                # this variant's skills/profile files. DockerRunner bind-mounts
                # its entries into the container home (sandbox.home).
                profile_dir = run_dir / "agentdiff-profile"
                profile_dir.mkdir(parents=True, exist_ok=True)
                provisioned = _provision_profile(cfg, profile_dir, variant, source)
                workspace_info["profile_isolated"] = True
                if provisioned:
                    workspace_info["profile_skills"] = provisioned
            runner = build_runner(cfg, workspace, variant, profile_dir=profile_dir)
            setup_cmds = list(task.setup_commands) + list(cfg.sandbox.setup)
            if setup_cmds:
                setup_seconds, setup_err = _run_setup_commands(
                    workspace,
                    setup_cmds,
                    timeout,
                    runner,
                )
                if setup_err:
                    raise RuntimeError(f"sandbox preparation failed: {setup_err}")
            # variant config files / skills overlaid before the agent runs
            if variant.config_files:
                overlay_files(
                    workspace,
                    {d: str(_resolve(source, s)) for d, s in variant.config_files.items()},
                )
            for skill in variant.skills:
                skill_path = _resolve(source, skill)
                dest = f".agentdiff/skills/{skill_path.name}"
                overlay_files(workspace, {dest: str(skill_path)})
        except Exception as exc:
            error_message = redact(str(exc))
            status = RunStatus.ERROR.value
            writer.write(
                AgentEvent(
                    event_type="warning",
                    source="agentdiff",
                    payload={"message": f"sandbox preparation failed: {error_message}"},
                )
            )
            _finish(
                writer,
                run_dir,
                record,
                status,
                error_message,
                checks,
                setup_seconds,
                eval_seconds,
                agent_seconds,
                patch,
                workspace_info,
                store,
                caps,
                prices,
                variant,
                wall_start,
            )
            return _get(store, exp_id, run_id)

        # --- agent execution ---
        context = RunContext(
            run_id=run_id,
            workspace=workspace,
            prompt=task.prompt,
            timeout_seconds=timeout,
            project_root=source,
            env_extra=env_extra,
            runner=runner,
        )
        prepared = None
        agent_error: Exception | None = None
        agent_start = time.time()
        try:
            prepared = adapter.prepare(context, variant)
            for event in adapter.execute(context, prepared):
                writer.write(event)
            agent_seconds = round(time.time() - agent_start, 3)
            adapter.finalize(context, prepared)
        except AgentTimeoutError as exc:
            agent_error = exc
            agent_seconds = round(time.time() - agent_start, 3)
        except (AgentNotInstalledError, UnsupportedCapabilityError, AgentExecutionError) as exc:
            agent_error = exc
            agent_seconds = round(time.time() - agent_start, 3)
        except Exception as exc:  # unexpected adapter failure -> invalid run
            agent_error = exc
            agent_seconds = round(time.time() - agent_start, 3)

        # capture diff even for partial/timed-out runs
        try:
            patch = capture_diff(workspace)
        except Exception:
            patch = ""

        # Scrub agent edits to test files before evaluation (the captured
        # patch above still records them). Hidden eval_files overlay next.
        if cfg.execution.scrub_test_edits and patch:
            try:
                changed = _changed_files_from_patch(patch)
                test_paths = [
                    p for p in changed if is_test_path(p) and p not in (task.eval_files or {})
                ]
                if test_paths:
                    scrubbed = restore_test_files(workspace, test_paths)
                    if scrubbed:
                        workspace_info["scrubbed_test_files"] = scrubbed
            except Exception:
                pass

        if isinstance(agent_error, AgentTimeoutError):
            status = RunStatus.TIMEOUT.value
            error_message = redact(str(agent_error))
        elif agent_error is not None:
            status = RunStatus.ERROR.value
            error_message = redact(str(agent_error))
        else:
            # --- evaluation (hidden files overlaid only after agent + diff) ---
            eval_start = time.time()
            try:
                if task.eval_files:
                    overlay_files(
                        workspace, {d: str(_resolve(source, s)) for d, s in task.eval_files.items()}
                    )
                checks = evaluate_workspace(  # type: ignore[arg-type]
                    workspace,
                    task.verification,
                    env=None,
                    runner=runner,
                )
            except Exception as exc:
                error_message = redact(f"evaluation failure: {exc}")
                evaluation_failed = True
                checks = []
            eval_seconds = round(time.time() - eval_start, 3)
            if evaluation_failed:
                status = RunStatus.ERROR.value
            else:
                status = (
                    RunStatus.SUCCEEDED.value if checks_passed(checks) else RunStatus.FAILED.value
                )
            writer.write(
                AgentEvent(
                    event_type="verification_completed",
                    source="agentdiff",
                    payload={"passed": status == RunStatus.SUCCEEDED.value},
                )
            )
        writer.write(
            AgentEvent(
                event_type="run_completed"
                if status in (RunStatus.SUCCEEDED.value, RunStatus.FAILED.value)
                else "run_failed",
                source="agentdiff",
                payload={"status": status},
            )
        )
    except Exception as exc:
        status = RunStatus.ERROR.value
        error_message = redact(str(exc))
    finally:
        if not keep_workspace and workspace.exists():
            remove_tree(workspace)
        if profile_dir is not None and profile_dir.exists():
            remove_tree(profile_dir)
    if status is None:
        status = RunStatus.ERROR.value
    return _finish(
        writer,
        run_dir,
        record,
        status,
        error_message,
        checks,
        setup_seconds,
        eval_seconds,
        agent_seconds,
        patch,
        workspace_info,
        store,
        caps,
        prices,
        variant,
        wall_start,
    )


def _get(store: Repository, exp_id: str, run_id: str) -> dict:
    run = store.get_run(exp_id, run_id)
    return run if run is not None else {"id": run_id, "experiment_id": exp_id}


def _finish(
    writer,
    run_dir,
    record,
    status,
    error_message,
    checks,
    setup_seconds,
    eval_seconds,
    agent_seconds,
    patch,
    workspace_info,
    store,
    caps,
    prices,
    variant,
    wall_start,
) -> dict:
    writer.close()
    # metrics from persisted events (single source of truth)
    events = list(read_events(run_dir / "events.jsonl"))
    usages, cumulative = collect_usages(events)
    usage = aggregate_tokens(usages, cumulative=cumulative)
    tokens_dict = usage.model_dump()
    tokens_dict["total"] = usage.total
    has_tokens = bool(usages)
    reported = reported_cost_usd(events)
    cost: float | None = reported
    if reported is not None:
        cost_source = "reported"
    else:
        cost = estimate_cost_usd(usage, variant.model, prices) if has_tokens else None
        cost_source = "estimated" if cost is not None else "unavailable"

    (run_dir / "changes.patch").write_text(patch, encoding="utf-8")
    (run_dir / "verification.json").write_text(
        json.dumps([c.model_dump() for c in checks], indent=2), encoding="utf-8"
    )
    lines_added, lines_removed, diff_bytes = diff_stats(patch)
    metrics = {
        "tokens": tokens_dict if has_tokens else None,
        "tokens_source": "reported" if has_tokens else "unavailable",
        "cost_usd": cost,
        "cost_source": cost_source,
        "files_changed": _changed_files_from_patch(patch),
        "lines_added": lines_added,
        "lines_removed": lines_removed,
        "diff_bytes": diff_bytes,
    }
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    log_tail = "\n".join(
        str(e.payload.get("text", "")) for e in events if e.event_type == "agent_message"
    )
    (run_dir / "agent.log").write_text(redact(log_tail)[-20000:], encoding="utf-8")

    record.update(
        {
            "status": status,
            "duration_seconds": round(time.time() - wall_start, 3),
            "agent_duration_seconds": agent_seconds,
            "setup_duration_seconds": round(setup_seconds or 0.0, 3),
            "evaluation_duration_seconds": round(eval_seconds or 0.0, 3),
            "total_tokens": usage.total if has_tokens else None,
            "tokens": tokens_dict if has_tokens else None,
            "cost_usd": cost,
            "cost_source": cost_source,
            "error_message": error_message,
            "finished_at": utc_now(),
        }
    )
    metadata = {
        **record,
        "metrics": metrics,
        "workspace": workspace_info,
        "checks": [c.model_dump() for c in checks],
    }
    (run_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, default=str), encoding="utf-8"
    )
    store.upsert_run(record)
    return record


def _changed_files_from_patch(patch: str) -> list[str]:
    files = []
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            files.append(line[6:].strip())
        elif line.startswith("+++ "):
            files.append(line[4:].strip())
    return files


def _write_manifest(cfg, source, exp_id, exp_dir, plan) -> dict:
    adapters_info = {}
    for name, variant in cfg.variants.items():
        adapter = get_adapter(variant.agent)
        try:
            det = adapter.detect()
            det_dict = det.model_dump() if hasattr(det, "model_dump") else {"agent": variant.agent}
        except Exception:
            det_dict = {"agent": variant.agent, "installed": False}
        try:
            caps = adapter.capabilities()
            caps_dict = caps.model_dump() if hasattr(caps, "model_dump") else {}
        except Exception:
            caps_dict = {}
        adapters_info[name] = {"detection": det_dict, "capabilities": caps_dict}
    manifest = {
        "schema_version": 1,
        "experiment_id": exp_id,
        "created_at": utc_now(),
        "agentdiff_version": __version__,
        "source": {
            "root_name": Path(source).name,
            "base_commits": {
                t.id: _base_commit_sha(Path(source), t.base_commit) for t in cfg.tasks
            },
        },
        "config": _manifest_config(cfg),
        "plan": [p.model_dump() for p in plan],
        "design": {
            "paired_tasks_planned": len(cfg.tasks),
            "repeats": cfg.execution.repeats,
            "planning_mde_pp_conservative": planning_mde_pp(len(cfg.tasks)),
            "planning_note": (
                "assumed per-task delta SD 50 pp, alpha 0.05, power 0.8; "
                "repeats do not replace paired tasks"
            ),
        },
        "adapters": adapters_info,
    }
    exp_dir.mkdir(parents=True, exist_ok=True)
    (exp_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


async def _schedule(
    entries_with_index,
    cfg,
    source,
    exp_dir,
    store,
    exp_id,
    prices,
    keep_workspace,
    tracker: BudgetTracker,
) -> list[dict]:
    parallelism = max(1, cfg.execution.parallelism)
    results: list[dict] = []
    idx = 0
    running: dict[asyncio.Task, PlanEntry] = {}
    entries = entries_with_index
    while idx < len(entries) or running:
        while (
            len(running) < parallelism
            and idx < len(entries)
            and tracker.exceeded_reason() is None
            and (
                cfg.execution.budget.max_runs is None
                or tracker.completed_runs + len(running) + (len(results))
                < cfg.execution.budget.max_runs
                or tracker.completed_runs == 0
            )
        ):
            # max_runs as a hard cap on *executed* runs (preflight already checks plan size)
            if (
                cfg.execution.budget.max_runs is not None
                and tracker.completed_runs + len(running) >= cfg.execution.budget.max_runs
            ):
                break
            entry, plan_index = entries[idx]
            idx += 1
            task = asyncio.create_task(
                asyncio.to_thread(
                    _execute_one,
                    entry,
                    plan_index,
                    cfg,
                    source,
                    exp_dir,
                    store,
                    exp_id,
                    prices,
                    keep_workspace,
                )
            )
            running[task] = entry
        if running:
            done, _ = await asyncio.wait(set(running), return_when=asyncio.FIRST_COMPLETED)
            for finished in done:
                entry = running.pop(finished)
                try:
                    record = finished.result()
                except Exception as exc:  # _execute_one should not raise; belt and braces
                    record = {
                        "id": "unknown",
                        "status": RunStatus.ERROR.value,
                        "error_message": redact(str(exc)),
                    }
                tracker.record(record)
                results.append(record)
        elif idx < len(entries):
            break
    # remaining entries: budget stopped scheduling -> mark them, do not execute
    reason = tracker.exceeded_reason() or "budget exceeded"
    while idx < len(entries):
        entry, plan_index = entries[idx]
        idx += 1
        run_id = f"run_{plan_index:03d}"
        run_dir = exp_dir / "runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "experiment_id": exp_id,
            "id": run_id,
            "plan_index": plan_index,
            "task_id": entry.task_id,
            "variant_name": entry.variant_name,
            "repeat_index": entry.repeat,
            "status": RunStatus.BUDGET_EXCEEDED.value,
            "model": cfg.variants[entry.variant_name].model,
            "agent_version": None,
            "duration_seconds": 0.0,
            "agent_duration_seconds": None,
            "setup_duration_seconds": None,
            "evaluation_duration_seconds": None,
            "total_tokens": None,
            "tokens": None,
            "cost_usd": None,
            "cost_source": "unavailable",
            "error_message": reason,
            "started_at": None,
            "finished_at": utc_now(),
            "run_dir": str(run_dir),
        }
        (run_dir / "metadata.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        store.upsert_run(record)
        results.append(record)
    return results


async def run_experiment(
    cfg: BenchmarkConfig,
    source_root: Path,
    *,
    state_root: Path | None = None,
    prices: dict | None = None,
    keep_workspace: bool = False,
    exp_id: str | None = None,
    _entries: list[tuple[PlanEntry, int]] | None = None,
    _manifest_plan: list[PlanEntry] | None = None,
    _skip_preflight: bool = False,
) -> dict:
    source = Path(source_root)
    state_root = Path(state_root) if state_root else source / ".agentdiff"
    store = Repository(state_root / "state.db")
    plan = _manifest_plan or plan_matrix(cfg)
    entries = _entries if _entries is not None else [(p, i) for i, p in enumerate(plan)]

    capabilities: dict = {}
    for name, variant in cfg.variants.items():
        adapter = get_adapter(variant.agent)
        caps = adapter.capabilities()
        capabilities[name] = caps
        validate_variant_capabilities(variant, caps)

    tracker = BudgetTracker(cfg.execution.budget)
    if not _skip_preflight:
        tracker.preflight(cfg, len(plan), capabilities, prices)

    exp_id = exp_id or new_experiment_id()
    exp_dir = experiment_dir(state_root, exp_id)
    exp_dir.mkdir(parents=True, exist_ok=True)
    (exp_dir / "runs").mkdir(exist_ok=True)
    _write_manifest(cfg, source, exp_id, exp_dir, plan)
    store.create_experiment(exp_id, cfg.benchmark.name, str(exp_dir / "manifest.json"))
    try:
        results = await _schedule(
            entries, cfg, source, exp_dir, store, exp_id, prices, keep_workspace, tracker
        )
    finally:
        store.set_experiment_status(exp_id, "completed")
    return {
        "experiment_id": exp_id,
        "status": "completed",
        "runs": results,
        "experiment_dir": str(exp_dir),
        "state_root": str(state_root),
    }


def _apply_patch_file(workspace: Path, patch_path: Path) -> str | None:
    proc = subprocess.run(
        ["git", "-C", str(workspace), "apply", "--whitespace=nowarn", str(patch_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if proc.returncode != 0:
        return redact((proc.stderr or proc.stdout or "git apply failed").strip()[-1000:])
    return None


def validate_task_controls(cfg: BenchmarkConfig, source_root: Path, repeats: int = 2) -> dict:
    """SWE-bench-style control validation for every task (no agent runs).

    For each task, throwaway workspaces are prepared in Docker and the task's
    own checks are executed under three controls, each repeated `repeats`
    times (default 2, so a flaky check that flips between runs is caught
    instead of landing in a basket by luck):
    - base: every fail_to_pass check must FAIL and every pass_to_pass check
      must PASS at base_commit in every repeat (with hidden eval_files);
    - reference (only if task.reference_patch set): every required check
      must pass after applying the reference patch in every repeat;
    - faulty (only if task.faulty_patch set, requires reference_patch): at
      least one fail_to_pass check must fail after reference+faulty patches
      in every repeat (the faulty variant must never survive the suite).
    Returns {"ok": bool, "tasks": [{task_id, ok, problems, checks}]} where
    checks maps control name -> [{id, role, passed, passed_repeats}] with
    `passed` meaning "passed in every repeat". A task with no fail_to_pass
    check declared is reported as a problem.
    """
    source = Path(source_root)
    dummy_variant = AgentVariant(agent="fake")
    task_results: list[dict] = []

    def run_control_once(task, label: str, patches: list[str]) -> tuple[list, str | None]:
        tmp = Path(tempfile.mkdtemp(prefix=f"agentdiff-control-{label}-"))
        workspace = tmp / "ws"
        try:
            prepare_workspace(source, workspace, base_commit=task.base_commit)
            runner = build_runner(cfg, workspace, dummy_variant, profile_dir=None)
            timeout = task.timeout_seconds or cfg.execution.timeout_seconds
            setup_cmds = list(task.setup_commands) + list(cfg.sandbox.setup)
            if setup_cmds:
                _secs, err = _run_setup_commands(workspace, setup_cmds, timeout, runner)
                if err:
                    return [], f"setup failed: {err}"
            for patch_rel in patches:
                err = _apply_patch_file(workspace, _resolve(source, patch_rel))
                if err:
                    return [], f"patch {patch_rel} did not apply: {err}"
            if task.eval_files:
                overlay_files(
                    workspace, {d: str(_resolve(source, s)) for d, s in task.eval_files.items()}
                )
            checks = evaluate_workspace(  # type: ignore[arg-type]
                workspace, task.verification, env=None, runner=runner
            )
            return list(checks), None
        except Exception as exc:
            return [], redact(str(exc))
        finally:
            remove_tree(tmp)

    def run_control(task, label: str, patches: list[str]) -> tuple[list[list], str | None]:
        all_results: list[list] = []
        for repeat_index in range(max(1, repeats)):
            checks, err = run_control_once(task, f"{label}-{repeat_index}", patches)
            if err:
                return [], err
            all_results.append(checks)
        return all_results, None

    def aggregate(task, all_results: list[list]) -> list[dict]:
        entries: list[dict] = []
        for check in task.verification:
            outs = [
                next(c.passed for c in reps if c.id == check.id)
                for reps in all_results
                if any(c.id == check.id for c in reps)
            ]
            entries.append(
                {
                    "id": check.id,
                    "role": getattr(check, "role", "general"),
                    "passed": all(outs) if outs else False,
                    "passed_repeats": f"{sum(outs)}/{len(outs)}",
                }
            )
        return entries

    def outcomes(all_results: list[list], check_id: str) -> list[bool]:
        return [
            next(c.passed for c in reps if c.id == check_id)
            for reps in all_results
            if any(c.id == check_id for c in reps)
        ]

    for task in cfg.tasks:
        problems: list[str] = []
        controls: dict[str, list[dict]] = {}
        f2p_ids = [
            c.id for c in task.verification if getattr(c, "role", "general") == "fail_to_pass"
        ]
        if not f2p_ids:
            problems.append("no fail_to_pass check declared")

        base_results, err = run_control(task, "base", [])
        if err:
            problems.append(f"base control failed to run: {err}")
        else:
            controls["base"] = aggregate(task, base_results)
            for cid in f2p_ids:
                outs = outcomes(base_results, cid)
                if any(outs):
                    problems.append(
                        f"fail_to_pass check '{cid}' passes at base_commit in "
                        f"{sum(outs)}/{len(outs)} runs (must fail every time)"
                    )
            for c in task.verification:
                if getattr(c, "role", "general") == "pass_to_pass":
                    outs = outcomes(base_results, c.id)
                    if outs and not all(outs):
                        problems.append(
                            f"pass_to_pass check '{c.id}' fails at base_commit in "
                            f"{len(outs) - sum(outs)}/{len(outs)} runs (must pass every time)"
                        )

        if task.reference_patch:
            ref_results, err = run_control(task, "reference", [task.reference_patch])
            if err:
                problems.append(f"reference control failed to run: {err}")
            else:
                controls["reference"] = aggregate(task, ref_results)
                agg_by_id = {e["id"]: e for e in controls["reference"]}
                failed = [
                    c.id
                    for c in task.verification
                    if c.required and not agg_by_id.get(c.id, {}).get("passed", False)
                ]
                if failed:
                    problems.append(
                        "reference_patch does not pass required checks: " + ", ".join(failed)
                    )
        if task.faulty_patch:
            faulty_results, err = run_control(
                task, "faulty", [p for p in (task.reference_patch, task.faulty_patch) if p]
            )
            if err:
                problems.append(f"faulty control failed to run: {err}")
            else:
                controls["faulty"] = aggregate(task, faulty_results)
                survived = [
                    idx
                    for idx, reps in enumerate(faulty_results)
                    if f2p_ids
                    and all(next(c.passed for c in reps if c.id == cid) for cid in f2p_ids)
                ]
                if survived:
                    problems.append(
                        "faulty_patch survived all fail_to_pass checks in "
                        f"repeat(s) {survived} (suite too weak)"
                    )

        task_results.append(
            {"task_id": task.id, "ok": not problems, "problems": problems, "checks": controls}
        )

    return {"ok": all(t["ok"] for t in task_results), "tasks": task_results}


async def resume_experiment(
    exp_id: str,
    *,
    state_root: Path,
    source_root: Path,
    prices: dict | None = None,
    keep_workspace: bool = False,
) -> dict:
    state_root = Path(state_root)
    store = Repository(state_root / "state.db")
    manifest = load_manifest(state_root, exp_id)
    cfg = config_from_manifest(manifest)
    plan = [PlanEntry.model_validate(p) for p in manifest.get("plan", [])] or plan_matrix(cfg)
    existing = {
        (r["task_id"], r["variant_name"], r["repeat_index"]): r for r in store.get_runs(exp_id)
    }
    entries: list[tuple[PlanEntry, int]] = []
    for i, entry in enumerate(plan):
        key = (entry.task_id, entry.variant_name, entry.repeat)
        current = existing.get(key)
        if current is None or current.get("status") not in TERMINAL_STATUSES:
            entries.append((entry, i))
    return await run_experiment(
        cfg,
        Path(source_root),
        state_root=state_root,
        prices=prices,
        keep_workspace=keep_workspace,
        exp_id=exp_id,
        _entries=entries,
        _manifest_plan=plan,
        _skip_preflight=True,
    )


async def rerun_experiment(
    exp_id: str,
    *,
    state_root: Path,
    source_root: Path,
    prices: dict | None = None,
    keep_workspace: bool = False,
) -> dict:
    state_root = Path(state_root)
    manifest = load_manifest(state_root, exp_id)
    cfg = config_from_manifest(manifest)
    return await run_experiment(
        cfg,
        Path(source_root),
        state_root=state_root,
        prices=prices,
        keep_workspace=keep_workspace,
    )

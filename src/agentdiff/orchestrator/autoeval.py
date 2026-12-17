from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path

from agentdiff.agents.base import RunContext, get_adapter, validate_variant_capabilities
from agentdiff.config.schema import BenchmarkConfig
from agentdiff.domain.models import AgentVariant, CommandCheck, FileCheck
from agentdiff.evaluation.engine import evaluate_workspace
from agentdiff.orchestrator import engine as _engine
from agentdiff.orchestrator.engine import (
    _apply_patch_file,
    _provision_profile,
    _resolve,
    _run_setup_commands,
    run_experiment,
)
from agentdiff.reporting.summary import build_summary
from agentdiff.sandbox.workspace import overlay_files, prepare_workspace, remove_tree
from agentdiff.security.redact import redact

MAX_CRITERIA = 8
_DENIED_COMMAND_SUBSTRINGS = (
    "rm -rf",
    "rm -fr",
    "mkfs",
    "dd if=",
    "shutdown",
    "reboot",
    "git commit",
    "git push",
)


class AutoevalError(RuntimeError):
    pass


def _slug(text: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40].strip("-")
    return slug or fallback


def parse_criteria(text: str) -> tuple[list, list[dict]]:
    """Parse agent-proposed criteria JSON into checks, dropping unsafe items.

    Returns (checks, dropped) where dropped entries are {"id", "reason"}.
    Only deterministic `command` and `file` checks are accepted; every kept
    check becomes a required fail_to_pass check for the frozen suite.
    """
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("["), text.rfind("]")
        if start == -1 or end <= start:
            raise AutoevalError("criteria proposal is not a JSON array")
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AutoevalError(f"criteria proposal is not valid JSON: {exc}") from exc
    if not isinstance(data, list):
        raise AutoevalError("criteria proposal must be a JSON array")

    checks: list = []
    dropped: list[dict] = []
    seen: set[str] = set()
    for idx, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            dropped.append({"id": f"entry-{idx}", "reason": "invalid_entry"})
            continue
        cid = _slug(str(item.get("id") or ""), f"check-{idx}")
        if cid in seen:
            dropped.append({"id": cid, "reason": "duplicate_id"})
            continue
        if len(checks) >= MAX_CRITERIA:
            dropped.append({"id": cid, "reason": "too_many_criteria"})
            continue
        kind = str(item.get("kind") or "command")
        if kind == "command":
            command = str(item.get("command") or "").strip()
            if not command:
                dropped.append({"id": cid, "reason": "empty_command"})
                continue
            if len(command) > 500:
                dropped.append({"id": cid, "reason": "command_too_long"})
                continue
            if any(bad in command.lower() for bad in _DENIED_COMMAND_SUBSTRINGS):
                dropped.append({"id": cid, "reason": "denied_command"})
                continue
            checks.append(CommandCheck(id=cid, command=command, required=True, role="fail_to_pass"))
            seen.add(cid)
        elif kind == "file":
            path = str(item.get("path") or "")
            mode = str(item.get("mode") or "exists")
            if mode not in ("exists", "absent", "contains", "not_contains"):
                dropped.append({"id": cid, "reason": "bad_mode"})
                continue
            parts = Path(path).parts
            if not path or Path(path).is_absolute() or ".." in parts:
                dropped.append({"id": cid, "reason": "bad_path"})
                continue
            contains = item.get("contains")
            if mode in ("contains", "not_contains") and not contains:
                dropped.append({"id": cid, "reason": "missing_contains"})
                continue
            checks.append(
                FileCheck(
                    id=cid,
                    path=path,
                    mode=mode,
                    contains=str(contains) if contains is not None else None,
                    required=True,
                    role="fail_to_pass",
                )
            )
            seen.add(cid)
        else:
            dropped.append({"id": cid, "reason": "unsupported_kind"})
    return checks, dropped


def _proposal_prompt(task, variant) -> str:
    skills = ", ".join(variant.skills) if variant.skills else "none"
    return (
        "You are proposing evaluation criteria for a coding task. Read the "
        "workspace files and any SKILL.md instructions available to you, then "
        "write a file criteria.json containing ONLY a JSON array of at most "
        f"{MAX_CRITERIA} deterministic checks. Task prompt:\n{task.prompt}\n"
        f"Skills available to the candidate: {skills}\n"
        "Each entry is either "
        '{"id": "short-id", "kind": "command", "command": "...", "rationale": "..."} or '
        '{"id": "short-id", "kind": "file", "path": "output.txt", '
        '"mode": "exists|absent|contains|not_contains", "contains": "...", '
        '"rationale": "..."}. '
        "A correct solution must pass every check and the untouched base must "
        "fail them. Checks must be executable, not opinions. Do not solve the "
        "task itself; only write criteria.json."
    )


def _run_agent_once(
    cfg: BenchmarkConfig,
    source: Path,
    task,
    variant,
    prompt: str,
    tmp_root: Path,
    label: str,
    *,
    keep_workspace: bool = False,
) -> tuple[Path | None, str | None, str | None]:
    """Run one agent in a throwaway workspace.

    Returns (snapshot_dir_or_None, criteria_json_text_or_None, error_or_None).
    With keep_workspace the post-run workspace is copied to label/snapshot.
    """
    work = tmp_root / label / "work"
    profile_dir: Path | None = None
    snapshot: Path | None = None
    criteria_text: str | None = None
    error: str | None = None
    try:
        prepare_workspace(source, work, base_commit=task.base_commit)
        if cfg.execution.provision_skills_to_profile or variant.profile_files:
            profile_dir = tmp_root / label / "profile"
            profile_dir.mkdir(parents=True, exist_ok=True)
            _provision_profile(cfg, profile_dir, variant, source)
        runner = _engine.build_runner(cfg, work, variant, profile_dir=profile_dir)
        timeout = task.timeout_seconds or cfg.execution.timeout_seconds
        setup_cmds = list(task.setup_commands) + list(cfg.sandbox.setup)
        if setup_cmds:
            _secs, err = _run_setup_commands(work, setup_cmds, timeout, runner)
            if err:
                raise RuntimeError(f"setup failed: {err}")
        if variant.config_files:
            overlay_files(
                work,
                {d: str(_resolve(source, s)) for d, s in variant.config_files.items()},
            )
        for skill in variant.skills:
            skill_path = _resolve(source, skill)
            overlay_files(work, {f".agentdiff/skills/{skill_path.name}": str(skill_path)})

        adapter = get_adapter(variant.agent)
        validate_variant_capabilities(variant, adapter.capabilities())
        context = RunContext(
            run_id=f"autoeval-{label}",
            workspace=work,
            prompt=prompt,
            timeout_seconds=timeout,
            project_root=source,
            env_extra=dict(variant.env or {}),
            runner=runner,
        )
        try:
            prepared = adapter.prepare(context, variant)
            for _event in adapter.execute(context, prepared):
                pass
            adapter.finalize(context, prepared)
        except Exception as exc:  # keep whatever the agent managed to write
            error = redact(str(exc))
        criteria_file = work / "criteria.json"
        if criteria_file.is_file():
            criteria_text = criteria_file.read_text(encoding="utf-8", errors="replace")
        if keep_workspace:
            snapshot = tmp_root / label / "snapshot"
            shutil.copytree(work, snapshot)
    except Exception as exc:
        error = redact(str(exc))
    finally:
        remove_tree(work)
        if profile_dir is not None:
            remove_tree(profile_dir)
    return snapshot, criteria_text, error


def _pilot_snapshot(cfg: BenchmarkConfig, source: Path, task, candidate, tmp_root: Path) -> Path:
    label = f"pilot-{task.id}"
    if task.reference_patch:
        work = tmp_root / label / "work"
        prepare_workspace(source, work, base_commit=task.base_commit)
        err = _apply_patch_file(work, _resolve(source, task.reference_patch))
        if err:
            remove_tree(work)
            raise AutoevalError(f"reference_patch for task {task.id} did not apply: {err}")
        return work
    snapshot, _criteria, error = _run_agent_once(
        cfg, source, task, candidate, task.prompt, tmp_root, label, keep_workspace=True
    )
    if snapshot is None:
        raise AutoevalError(f"pilot run for task {task.id} produced no workspace: {error}")
    return snapshot


def _eval_checks_on(cfg: BenchmarkConfig, checks: list, workspace: Path) -> dict[str, bool]:
    runner = _engine.build_runner(cfg, workspace, AgentVariant(agent="fake"), profile_dir=None)
    results = evaluate_workspace(workspace, checks, env=None, runner=runner)  # type: ignore[arg-type]
    return {r.id: r.passed for r in results}


def _assess_stability(
    cfg: BenchmarkConfig,
    source: Path,
    task,
    checks: list,
    pilot_snapshot: Path,
    stability_repeats: int,
    tmp_root: Path,
) -> tuple[list, list[dict]]:
    base_outcomes: dict[str, list[bool]] = {c.id: [] for c in checks}
    pilot_outcomes: dict[str, list[bool]] = {c.id: [] for c in checks}
    for repeat in range(stability_repeats):
        base_ws = tmp_root / f"base-{task.id}-{repeat}" / "ws"
        try:
            prepare_workspace(source, base_ws, base_commit=task.base_commit)
            got = _eval_checks_on(cfg, checks, base_ws)
            for cid, passed in got.items():
                base_outcomes[cid].append(passed)
        finally:
            remove_tree(base_ws.parent)

        pilot_ws = tmp_root / f"pilot-{task.id}-{repeat}" / "ws"
        try:
            shutil.copytree(pilot_snapshot, pilot_ws)
            got = _eval_checks_on(cfg, checks, pilot_ws)
            for cid, passed in got.items():
                pilot_outcomes[cid].append(passed)
        finally:
            remove_tree(pilot_ws.parent)

    stable: list = []
    dropped: list[dict] = []
    for check in checks:
        base = base_outcomes[check.id]
        pilot = pilot_outcomes[check.id]
        if len(set(base)) > 1 or len(set(pilot)) > 1:
            dropped.append({"id": check.id, "reason": "unstable"})
        elif base and all(base):
            dropped.append({"id": check.id, "reason": "passes_at_base"})
        elif pilot and not all(pilot):
            dropped.append({"id": check.id, "reason": "fails_on_pilot"})
        elif base and pilot:
            stable.append(check)
        else:
            dropped.append({"id": check.id, "reason": "no_outcome"})
    return stable, dropped


async def run_autoeval(
    cfg: BenchmarkConfig,
    source_root: Path,
    state_root: Path,
    *,
    criteria_file: str | Path | None = None,
    propose_from: str = "candidate",
    repeats: int | None = None,
    rounds: int = 3,
    stability_repeats: int = 2,
) -> dict:
    """Propose criteria with an agent, keep only stable ones, then measure.

    Stability: a criterion survives only if it fails at base in every base
    repeat and passes on the pilot solution in every pilot repeat. Survivors
    are frozen into the measurement config (the agent never sees them during
    measured runs, since they live only in harness config) and the experiment
    is re-run `rounds` times; `stable_conclusion` reports whether the paired
    delta kept the same sign in every round.
    """
    source = Path(source_root)
    state_root = Path(state_root)
    if propose_from not in cfg.variants:
        raise AutoevalError(f"--propose-from variant {propose_from!r} not found in config")
    if rounds < 1 or stability_repeats < 1:
        raise AutoevalError("rounds and stability-repeats must be at least 1")
    candidate_name = "candidate" if "candidate" in cfg.variants else propose_from
    candidate = cfg.variants[candidate_name]
    propose_variant = cfg.variants[propose_from]

    frozen = cfg.model_copy(deep=True)
    if repeats is not None:
        frozen.execution.repeats = repeats

    task_payloads: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="agentdiff-autoeval-") as td:
        tmp_root = Path(td)
        for task in cfg.tasks:
            criteria_text: str | None
            if criteria_file is not None:
                cf = Path(criteria_file)
                if not cf.is_absolute():
                    cf = source / cf
                if not cf.is_file():
                    raise AutoevalError(f"criteria file not found: {cf}")
                criteria_text = cf.read_text(encoding="utf-8")
            else:
                _snap, criteria_text, error = _run_agent_once(
                    cfg,
                    source,
                    task,
                    propose_variant,
                    _proposal_prompt(task, propose_variant),
                    tmp_root,
                    f"propose-{task.id}",
                )
                if criteria_text is None:
                    raise AutoevalError(
                        f"proposal agent for task {task.id} produced no criteria.json"
                        + (f": {error}" if error else "")
                    )
            checks, dropped = parse_criteria(criteria_text or "")
            if not checks:
                raise AutoevalError(f"no usable criteria proposed for task {task.id}: {dropped}")

            pilot_snapshot = _pilot_snapshot(cfg, source, task, candidate, tmp_root)
            try:
                stable, stability_dropped = _assess_stability(
                    cfg, source, task, checks, pilot_snapshot, stability_repeats, tmp_root
                )
            finally:
                cleanup_root = pilot_snapshot.parent
                if pilot_snapshot.name == "work":
                    remove_tree(cleanup_root)
                else:
                    remove_tree(pilot_snapshot)
                    try:
                        cleanup_root.rmdir()
                    except OSError:
                        pass
            dropped = dropped + stability_dropped

            frozen_task = next(t for t in frozen.tasks if t.id == task.id)
            frozen_task.verification = [c.model_copy(deep=True) for c in stable]  # type: ignore[assignment]
            task_payloads.append(
                {
                    "task_id": task.id,
                    "proposed": [c.id for c in checks],
                    "stable": [c.model_dump() for c in stable],
                    "dropped": dropped,
                }
            )

    if any(not t["stable"] for t in task_payloads):
        return {
            "ok": False,
            "tasks": task_payloads,
            "rounds": [],
            "stable_conclusion": False,
            "reason": "no stable criteria survived for at least one task; fix proposal or checks",
        }

    # The essence of autoeval: criteria are proposed and filtered ONCE, then
    # the whole solution is re-run `rounds` times against that single frozen
    # suite. Per-round deltas show sign stability; `pooled` aggregates every
    # measured run under the same criteria into one success count per variant.
    rounds_out: list[dict] = []
    pooled: dict[str, dict] = {}
    for round_index in range(1, rounds + 1):
        result = await run_experiment(frozen, source, state_root=state_root)
        summary = build_summary(state_root, result["experiment_id"])
        paired = summary.get("paired", {})
        rounds_out.append(
            {
                "round": round_index,
                "experiment_id": result["experiment_id"],
                "delta_pp": paired.get("delta_pp"),
                "paired_tasks": paired.get("paired_tasks"),
                "mde_pp": paired.get("mde_pp"),
                "note": paired.get("note"),
            }
        )
        for name in (summary.get("baseline"), summary.get("candidate")):
            if not name:
                continue
            v = summary.get("variants", {}).get(name, {})
            bucket = pooled.setdefault(name, {"n_success": 0, "n_valid": 0})
            bucket["n_success"] += int(v.get("n_success") or 0)
            bucket["n_valid"] += int(v.get("n_valid") or 0)
    for bucket in pooled.values():
        bucket["success_rate"] = (
            bucket["n_success"] / bucket["n_valid"] if bucket["n_valid"] else None
        )
    pooled_delta_pp = None
    pooled_baseline = summary.get("baseline")
    pooled_candidate = summary.get("candidate")
    if pooled_baseline in pooled and pooled_candidate in pooled:
        base_rate = pooled[pooled_baseline]["success_rate"]
        cand_rate = pooled[pooled_candidate]["success_rate"]
        if base_rate is not None and cand_rate is not None:
            pooled_delta_pp = round((cand_rate - base_rate) * 100.0, 4)

    deltas = [r["delta_pp"] for r in rounds_out if r["delta_pp"] is not None]
    signs = {(1 if d > 0 else -1 if d < 0 else 0) for d in deltas}
    stable_conclusion = len(deltas) == rounds and len(signs) == 1
    return {
        "ok": True,
        "tasks": task_payloads,
        "rounds": rounds_out,
        "pooled": pooled,
        "pooled_delta_pp": pooled_delta_pp,
        "stable_conclusion": stable_conclusion,
    }

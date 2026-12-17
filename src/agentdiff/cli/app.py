from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import typer
import yaml
from rich.console import Console
from rich.table import Table

from agentdiff import __version__
from agentdiff.agents.base import (
    AgentNotInstalledError,
    UnsupportedCapabilityError,
    get_adapter,
)
from agentdiff.cli.doctor import collect_doctor_report, default_config_path, find_git_root
from agentdiff.config.compare import build_compare_config
from agentdiff.config.schema import (
    BenchmarkConfig,
    ConfigError,
    load_config,
)
from agentdiff.discovery.git_tasks import (
    discover_candidates,
    materialize_task,
    parse_since,
    validate_candidate,
)
from agentdiff.metrics.stats import planning_mde_pp
from agentdiff.orchestrator.autoeval import AutoevalError, run_autoeval
from agentdiff.orchestrator.budget import BudgetExceededError, BudgetRejectedError
from agentdiff.orchestrator.engine import (
    experiment_dir,
    rerun_experiment,
    resume_experiment,
    run_experiment,
    validate_task_controls,
)
from agentdiff.reporting.badges import render_badge_for_metric
from agentdiff.reporting.builders import render_markdown
from agentdiff.reporting.reports import report_experiment
from agentdiff.reporting.summary import build_summary
from agentdiff.security.redact import redact
from agentdiff.storage.repository import Repository

app = typer.Typer(
    name="agentdiff",
    help="Benchmark your coding agents. Measure what actually works.",
    add_completion=False,
)
console = Console()


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"agentdiff {__version__}")
        raise typer.Exit(0)


@app.callback()
def main_callback(
    version: bool = typer.Option(
        None, "--version", callback=_version_callback, is_eager=True, help="Show version."
    ),
) -> None:
    pass


def _source() -> Path:
    return find_git_root(Path.cwd())


def _state_root(source: Path) -> Path:
    return source / ".agentdiff"


def _load_cfg(config: Path | None) -> tuple[BenchmarkConfig, Path]:
    source = _source()
    path = Path(config) if config else default_config_path(source)
    if not path.exists():
        typer.echo(f"error: config not found: {path} (run `agentdiff init` first)", err=True)
        raise typer.Exit(2)
    try:
        return load_config(path), path
    except ConfigError as exc:
        typer.echo(f"error: invalid configuration: {redact(str(exc))}", err=True)
        raise typer.Exit(2) from exc


def _load_pricing(path: Path | None) -> dict | None:
    if path is None:
        return None
    text = Path(path).read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = yaml.safe_load(text)
    if not isinstance(data, dict):
        typer.echo("error: pricing file must be a mapping of model -> prices", err=True)
        raise typer.Exit(2)
    return data


def _print_summary_table(summary: dict) -> None:
    table = Table(title=f"AgentDiff experiment {summary.get('experiment_id')}")
    table.add_column("Variant")
    table.add_column("Success")
    table.add_column("Median s")
    table.add_column("Tokens")
    table.add_column("Cost USD")
    for name, v in summary.get("variants", {}).items():
        rate = v.get("success_rate")
        table.add_row(
            str(name),
            "n/a" if rate is None else f"{rate * 100:.1f}%",
            "n/a"
            if v.get("median_duration_seconds") is None
            else f"{v['median_duration_seconds']:.1f}",
            "n/a" if v.get("total_tokens") is None else str(v["total_tokens"]),
            "unknown" if v.get("total_cost_usd") is None else f"{v['total_cost_usd']:.4f}",
        )
    console.print(table)
    paired = summary.get("paired", {})
    if paired.get("note"):
        console.print(
            f"[yellow]{paired['note']}[/yellow] (paired tasks: {paired.get('paired_tasks')})"
        )
    console.print(f"Report: {summary.get('experiment_dir')}/reports/index.html")


async def _run_and_report(cfg, source, state_root, prices, keep_workspace, ci):
    result = await run_experiment(
        cfg, source, state_root=state_root, prices=prices, keep_workspace=keep_workspace
    )
    paths = report_experiment(state_root, result["experiment_id"], formats=list(cfg.report.formats))
    gates_ok = bool(paths.get("gates_passed", True))
    if ci and os.environ.get("GITHUB_STEP_SUMMARY"):
        summary = build_summary(state_root, result["experiment_id"])
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write("\n" + render_markdown(summary) + "\n")
    payload = {
        "experiment_id": result["experiment_id"],
        "status": result["status"],
        "gates_passed": gates_ok,
        "experiment_dir": result["experiment_dir"],
        "runs": [
            {
                "id": r.get("id"),
                "task_id": r.get("task_id"),
                "variant_name": r.get("variant_name"),
                "status": r.get("status"),
                "total_tokens": r.get("total_tokens"),
                "cost_usd": r.get("cost_usd"),
            }
            for r in result.get("runs", [])
        ],
        "reports": {k: v for k, v in paths.items() if k != "gates_passed"},
    }
    return payload


def _execute(cfg, source, state_root, prices, keep_workspace, ci, json_output: bool) -> dict:
    try:
        payload = asyncio.run(_run_and_report(cfg, source, state_root, prices, keep_workspace, ci))
    except (BudgetExceededError, BudgetRejectedError) as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(1) from exc
    except (UnsupportedCapabilityError, AgentNotInstalledError) as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(1) from exc
    except ConfigError as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(2) from exc
    if json_output:
        typer.echo(json.dumps(payload))
    else:
        summary = build_summary(state_root, payload["experiment_id"])
        _print_summary_table(summary)
    if not payload.get("gates_passed", True):
        raise typer.Exit(1)
    return payload


# ---------------------------------------------------------------- commands
@app.command()
def init(
    path: Path = typer.Option(Path("."), "--path", help="Project root to initialize."),
    force: bool = typer.Option(False, "--force", help="Overwrite existing .agentdiff config."),
) -> None:
    """Create .agentdiff/benchmark.yaml, tasks/, variants/."""
    root = Path(path).resolve()
    agent_dir = root / ".agentdiff"
    cfg_path = agent_dir / "benchmark.yaml"
    if cfg_path.exists() and not force:
        typer.echo(f"error: {cfg_path} already exists (use --force to overwrite)", err=True)
        raise typer.Exit(1)
    preferred = "fake"
    for name in ("opencode", "codex"):
        try:
            if get_adapter(name).detect().installed:
                preferred = name
                break
        except Exception:
            continue
    agent_dir.mkdir(parents=True, exist_ok=True)
    (agent_dir / "tasks").mkdir(exist_ok=True)
    (agent_dir / "variants").mkdir(exist_ok=True)
    (agent_dir / ".gitignore").write_text("state.db*\nexperiments/\n", encoding="utf-8")
    cfg_path.write_text(
        f"""version: 1
benchmark:
  name: my-benchmark
  description: Compare coding agent configurations

execution:
  repeats: 1
  timeout_seconds: 600

sandbox:
  # Clean harness image (build from docker/Dockerfile.opencode in the repo).
  # The agent CLI must be installed in the image; host skills/logins are absent.
  image: agentdiff-opencode:local
  network:
    mode: unrestricted

variants:
  baseline:
    agent: {preferred}

  candidate:
    agent: {preferred}

tasks:
  - id: example-task
    title: Example task
    prompt: |
      Describe the change you want the agent to make.
    verification:
      - id: tests
        command: pytest -q
        required: true

report:
  formats: [html, markdown, json]
""",
        encoding="utf-8",
    )
    typer.echo(f"Initialized AgentDiff in {agent_dir} (default agent: {preferred})")
    typer.echo(
        "Next: edit .agentdiff/benchmark.yaml, then run `agentdiff validate` and `agentdiff run`."
    )


@app.command()
def doctor(
    json_output: bool = typer.Option(False, "--json", help="Output JSON."),
    config: Path | None = typer.Option(None, "--config", help="Config path to validate."),
) -> None:
    """Check git, docker, agents, and configuration."""
    source = _source()
    report = collect_doctor_report(source, config)
    if json_output:
        typer.echo(json.dumps(report, indent=2))
    else:
        table = Table(title="AgentDiff doctor")
        table.add_column("Check")
        table.add_column("Status")
        table.add_column("Details")
        table.add_row(
            "git", "ok" if report["git"]["available"] else "MISSING", report["git"]["version"] or ""
        )
        table.add_row(
            "docker",
            "ok"
            if report["docker"]["available"]
            else "MISSING (required: agents run only in Docker)",
            "",
        )
        for a in report["agents"]:
            table.add_row(
                f"agent:{a['agent']}",
                "installed" if a["installed"] else "not found",
                a.get("version") or "",
            )
        table.add_row(
            "config",
            "valid" if report["config"]["valid"] else (report["config"]["error"] or "missing"),
            report["config"]["path"],
        )
        console.print(table)
    if not report["git"]["available"]:
        raise typer.Exit(1)


@app.command()
def validate(
    config: Path | None = typer.Option(None, "--config", help="Config path."),
    json_output: bool = typer.Option(False, "--json", help="Output JSON."),
    controls: bool = typer.Option(
        False,
        "--controls",
        help="Also run base/reference/faulty control workspaces in Docker and "
        "verify fail_to_pass/pass_to_pass check roles (SWE-bench style).",
    ),
    controls_repeats: int = typer.Option(
        2,
        "--controls-repeats",
        min=1,
        help="Repetitions per control; outcomes must be consistent (flaky checks fail).",
    ),
) -> None:
    """Validate benchmark configuration strictly."""
    cfg, path = _load_cfg(config)
    if controls:
        source = _source()
        result = validate_task_controls(cfg, source, repeats=controls_repeats)
        if json_output:
            typer.echo(json.dumps(result, indent=2))
        else:
            for t in result["tasks"]:
                if t["ok"]:
                    typer.echo(f"[ok] task {t['task_id']}: controls pass")
                else:
                    typer.echo(f"[FAIL] task {t['task_id']}:")
                    for problem in t["problems"]:
                        typer.echo(f"  - {problem}")
        if not result["ok"]:
            raise typer.Exit(1)
        return
    design_mde = planning_mde_pp(len(cfg.tasks))
    info = {
        "valid": True,
        "config": str(path),
        "benchmark": cfg.benchmark.name,
        "tasks": len(cfg.tasks),
        "variants": list(cfg.variants),
        "planned_runs": len(cfg.tasks) * len(cfg.variants) * cfg.execution.repeats,
        "design_mde_pp_conservative": design_mde,
    }
    if json_output:
        typer.echo(json.dumps(info))
    else:
        typer.echo(f"Configuration valid: {path}")
        typer.echo(
            f"  benchmark={cfg.benchmark.name} tasks={len(cfg.tasks)} variants={list(cfg.variants)}"
        )
        typer.echo(f"  planned runs={info['planned_runs']}")
        if design_mde is not None:
            typer.echo(
                f"  conservative planning MDE: {design_mde:.1f} pp "
                f"(assumed per-task SD 50 pp, alpha 0.05, power 0.8)"
            )
            if design_mde > 50:
                typer.echo(
                    "  warning: this design can only detect very large effects; "
                    "add paired tasks (repeats do not replace tasks)"
                )


@app.command()
def autoeval(
    config: Path | None = typer.Option(None, "--config", help="Config path."),
    criteria_file: Path | None = typer.Option(
        None, "--criteria-file", help="Use this criteria.json instead of an agent proposal."
    ),
    propose_from: str = typer.Option(
        "candidate", "--propose-from", help="Variant whose agent proposes criteria."
    ),
    repeats: int | None = typer.Option(None, "--repeats", min=1),
    rounds: int = typer.Option(
        3, "--rounds", min=1, help="Measurement rounds with frozen criteria."
    ),
    stability_repeats: int = typer.Option(
        2, "--stability-repeats", min=1, help="Base/pilot repetitions per criterion."
    ),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Propose evaluation criteria, keep only stable ones, then measure in rounds.

    An agent drafts deterministic checks; a check survives only if it fails at
    base and passes on a pilot solution in every stability repeat. Survivors
    are frozen and the experiment is re-run `rounds` times with them.
    """
    cfg, _path = _load_cfg(config)
    source = _source()
    try:
        payload = asyncio.run(
            run_autoeval(
                cfg,
                source,
                _state_root(source),
                criteria_file=criteria_file,
                propose_from=propose_from,
                repeats=repeats,
                rounds=rounds,
                stability_repeats=stability_repeats,
            )
        )
    except AutoevalError as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(2) from exc
    if json_output:
        typer.echo(json.dumps(payload, indent=2))
    else:
        for t in payload["tasks"]:
            stable_ids = ", ".join(c["id"] for c in t["stable"]) or "none"
            typer.echo(f"task {t['task_id']}: stable criteria: {stable_ids}")
            for d in t["dropped"]:
                typer.echo(f"  dropped {d['id']}: {d['reason']}")
        for r in payload["rounds"]:
            typer.echo(
                f"round {r['round']}: experiment {r['experiment_id']}, "
                f"delta {r['delta_pp']} pp, MDE {r['mde_pp']} pp"
            )
        if payload.get("pooled_delta_pp") is not None:
            typer.echo(
                f"pooled over {len(payload['rounds'])} rounds: delta {payload['pooled_delta_pp']} pp"
            )
        typer.echo(f"stable conclusion: {payload.get('stable_conclusion')}")
        if not payload.get("ok"):
            typer.echo(payload.get("reason", "autoeval failed"), err=True)
    if not payload.get("ok"):
        raise typer.Exit(1)


@app.command()
def schema() -> None:
    """Print the JSON Schema for benchmark.yaml."""
    typer.echo(json.dumps(BenchmarkConfig.model_json_schema(), indent=2))


@app.command()
def run(
    config: Path | None = typer.Option(None, "--config", help="Config path."),
    repeats: int | None = typer.Option(None, "--repeats", min=1),
    parallel: int | None = typer.Option(None, "--parallel", min=1),
    ci: bool = typer.Option(
        False, "--ci", help="CI mode (writes GitHub step summary when available)."
    ),
    json_output: bool = typer.Option(False, "--json"),
    keep_workspace: bool = typer.Option(False, "--keep-workspace"),
    pricing_file: Path | None = typer.Option(None, "--pricing-file"),
) -> None:
    """Run a benchmark experiment from a config file."""
    cfg, _ = _load_cfg(config)
    if repeats is not None:
        cfg.execution.repeats = repeats
    if parallel is not None:
        cfg.execution.parallelism = parallel
    source = _source()
    _execute(
        cfg,
        source,
        _state_root(source),
        _load_pricing(pricing_file),
        keep_workspace,
        ci,
        json_output,
    )


@app.command()
def compare(
    baseline: str | None = typer.Option(None, "--baseline", help="Baseline agent."),
    candidate: str | None = typer.Option(None, "--candidate", help="Candidate agent."),
    agent: str | None = typer.Option(None, "--agent", help="Agent for both variants."),
    skill: str | None = typer.Option(None, "--skill", help="Skill applied only to candidate."),
    baseline_model: str | None = typer.Option(None, "--baseline-model"),
    candidate_model: str | None = typer.Option(None, "--candidate-model"),
    baseline_config: Path | None = typer.Option(
        None, "--baseline-config", help="Baseline config dir."
    ),
    candidate_config: Path | None = typer.Option(
        None, "--candidate-config", help="Candidate config dir."
    ),
    task: str | None = typer.Option(None, "--task", help="Task prompt."),
    verify: list[str] | None = typer.Option(
        None, "--verify", help="Verification command (repeatable)."
    ),
    repeats: int = typer.Option(1, "--repeats", min=1),
    image: str | None = typer.Option(None, "--image", help="Docker image with the agent CLI."),
    timeout: int = typer.Option(600, "--timeout", min=1),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print generated config and exit."),
    json_output: bool = typer.Option(False, "--json"),
    pricing_file: Path | None = typer.Option(None, "--pricing-file"),
) -> None:
    """Quick ad-hoc comparison of two agents/configurations."""
    try:
        cfg = build_compare_config(
            agent=agent,
            baseline_agent=baseline,
            candidate_agent=candidate,
            skill=skill,
            baseline_model=baseline_model,
            candidate_model=candidate_model,
            baseline_config=str(baseline_config) if baseline_config else None,
            candidate_config=str(candidate_config) if candidate_config else None,
            task_prompt=task,
            verify=list(verify) if verify else None,
            repeats=repeats,
            image=image,
            timeout_seconds=timeout,
        )
    except ValueError as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(2) from exc
    if dry_run:
        typer.echo(yaml.safe_dump(cfg.model_dump(), sort_keys=False))
        return
    source = _source()
    _execute(
        cfg, source, _state_root(source), _load_pricing(pricing_file), False, False, json_output
    )


@app.command()
def results(
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """List experiments."""
    source = _source()
    state_root = _state_root(source)
    if not (state_root / "state.db").exists():
        if json_output:
            typer.echo("[]")
        else:
            typer.echo("No experiments yet. Run `agentdiff run` first.")
        return
    store = Repository(state_root / "state.db")
    experiments = store.list_experiments()
    if json_output:
        typer.echo(json.dumps(experiments, indent=2))
        return
    table = Table(title="Experiments")
    for col in ("ID", "Name", "Status", "Created"):
        table.add_column(col)
    for e in experiments:
        table.add_row(
            str(e.get("id")), str(e.get("name")), str(e.get("status")), str(e.get("created_at"))
        )
    console.print(table)


@app.command()
def show(
    experiment_id: str = typer.Argument(...),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show one experiment's summary."""
    state_root = _state_root(_source())
    try:
        summary = build_summary(state_root, experiment_id)
    except FileNotFoundError as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(1) from exc
    if json_output:
        typer.echo(json.dumps(summary, indent=2, default=str))
    else:
        typer.echo(render_markdown(summary))


@app.command()
def report(
    experiment_id: str = typer.Argument(...),
    format_: str = typer.Option("markdown", "--format", help="html|markdown|json|csv|badge"),
    output: Path | None = typer.Option(None, "--output", help="Write to this file instead."),
    include_diffs: bool = typer.Option(
        False, "--include-diffs", help="Include code diffs in HTML (sensitive)."
    ),
) -> None:
    """Generate a report for an experiment."""
    state_root = _state_root(_source())
    fmt = format_.lower()
    if fmt == "badge":
        summary = build_summary(state_root, experiment_id)
        svg = render_badge_for_metric(summary, "success_rate")
        if output:
            Path(output).write_text(svg, encoding="utf-8")
            typer.echo(str(output))
        else:
            typer.echo(svg)
        return
    try:
        paths = report_experiment(
            state_root, experiment_id, formats=[fmt], include_diffs=include_diffs
        )
    except ValueError as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(2) from exc
    key = paths.get(fmt) or paths.get("markdown", next(iter(paths.values())))
    if output:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(str(key), str(output))
        typer.echo(str(output))
    else:
        typer.echo(str(key))


@app.command()
def badge(
    experiment_id: str = typer.Argument(...),
    metric: str = typer.Option(
        "success_rate", "--metric", help="success_rate|fewer_tokens|benchmarked"
    ),
    output: Path | None = typer.Option(None, "--output"),
) -> None:
    """Generate an SVG badge from actual experiment results."""
    state_root = _state_root(_source())
    summary = build_summary(state_root, experiment_id)
    try:
        svg = render_badge_for_metric(summary, metric)
    except ValueError as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(2) from exc
    if output:
        Path(output).write_text(svg, encoding="utf-8")
        typer.echo(str(output))
    else:
        typer.echo(svg)


@app.command()
def rerun(
    experiment_id: str = typer.Argument(...),
    json_output: bool = typer.Option(False, "--json"),
    pricing_file: Path | None = typer.Option(None, "--pricing-file"),
) -> None:
    """Re-run an experiment from its saved manifest (new experiment id)."""
    source = _source()
    state_root = _state_root(source)
    try:
        result = asyncio.run(
            rerun_experiment(
                experiment_id,
                state_root=state_root,
                source_root=source,
                prices=_load_pricing(pricing_file),
            )
        )
    except FileNotFoundError as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(1) from exc
    report_experiment(state_root, result["experiment_id"], formats=["markdown", "json", "html"])
    _emit_result(result, state_root, json_output)


@app.command()
def resume(
    experiment_id: str = typer.Argument(...),
    json_output: bool = typer.Option(False, "--json"),
    pricing_file: Path | None = typer.Option(None, "--pricing-file"),
) -> None:
    """Resume an interrupted experiment without re-running completed runs."""
    source = _source()
    state_root = _state_root(source)
    try:
        result = asyncio.run(
            resume_experiment(
                experiment_id,
                state_root=state_root,
                source_root=source,
                prices=_load_pricing(pricing_file),
            )
        )
    except FileNotFoundError as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(1) from exc
    report_experiment(state_root, result["experiment_id"], formats=["markdown", "json", "html"])
    _emit_result(result, state_root, json_output)


def _emit_result(result: dict, state_root: Path, json_output: bool) -> None:
    payload = {
        "experiment_id": result["experiment_id"],
        "status": result["status"],
        "experiment_dir": result.get("experiment_dir"),
        "runs": [
            {"id": r.get("id"), "variant_name": r.get("variant_name"), "status": r.get("status")}
            for r in result.get("runs", [])
        ],
    }
    if json_output:
        typer.echo(json.dumps(payload))
    else:
        _print_summary_table(build_summary(state_root, result["experiment_id"]))


@app.command()
def discover(
    since: str = typer.Option("90d", "--since", help="e.g. 90d, 2w, 30."),
    limit: int = typer.Option(20, "--limit", min=0),
    output: Path | None = typer.Option(
        None, "--output", help="Directory to materialize task YAML files into."
    ),
    validate_flag: bool = typer.Option(
        False, "--validate", help="Run fail-to-pass validation (slow)."
    ),
) -> None:
    """Discover benchmark task candidates from Git history. Nothing is written
    unless --output is given (explicit user confirmation)."""
    source = _source()
    try:
        candidates = discover_candidates(source, since=since, limit=limit)
    except ValueError as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(2) from exc
    if not candidates:
        typer.echo("No task candidates found.")
        return
    for c in candidates:
        extra = ""
        if validate_flag:
            cmd = c.get("verification_command") or "pytest -q"
            with tempfile.TemporaryDirectory(prefix="agentdiff-validate-") as td:
                res = validate_candidate(source, c, cmd, Path(td))
            c["status"] = res.get("status", "unverified")
            extra = f" validation={c['status']}"
        typer.echo(f"{c['id']}\t{c['title']}\tscore={c['score']}{extra}")
    if output:
        out_dir = Path(output)
        for c in candidates:
            p = materialize_task(c, out_dir / f"{c['id']}.yaml")
            typer.echo(f"wrote {p}")


@app.command()
def clean(
    older_than: str = typer.Option("30d", "--older-than", help="e.g. 30d, 2w."),
    yes: bool = typer.Option(False, "--yes", help="Skip confirmation."),
) -> None:
    """Delete old experiment results (requires confirmation unless --yes)."""
    source = _source()
    state_root = _state_root(source)
    if not (state_root / "state.db").exists():
        typer.echo("No experiments to clean.")
        return
    try:
        days = parse_since(older_than)
    except ValueError as exc:
        typer.echo(f"error: {redact(str(exc))}", err=True)
        raise typer.Exit(2) from exc
    cutoff = datetime.now(UTC) - timedelta(days=days)
    store = Repository(state_root / "state.db")
    old = []
    for e in store.list_experiments():
        created = e.get("created_at")
        if not created:
            continue
        try:
            dt = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        if dt < cutoff:
            old.append(e["id"])
    if not old:
        typer.echo("Nothing to clean.")
        return
    if not yes:
        confirmed = typer.confirm(f"Delete {len(old)} experiment(s): {', '.join(old)}?")
        if not confirmed:
            typer.echo("Aborted.")
            return
    for exp_id in old:
        d = experiment_dir(state_root, exp_id)
        if d.exists():
            shutil.rmtree(d)
        store.delete_experiment(exp_id)
    typer.echo(f"Deleted {len(old)} experiment(s).")


def main() -> None:
    app()


if __name__ == "__main__":
    main()

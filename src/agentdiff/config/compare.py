from __future__ import annotations

from pathlib import Path

from agentdiff.config.schema import (
    BenchmarkConfig,
    BenchmarkInfo,
    ExecutionConfig,
    ReportConfig,
)
from agentdiff.domain.models import AgentVariant, CommandCheck, Task


def _dir_mapping(path_str: str) -> dict[str, str]:
    root = Path(path_str)
    if not root.is_dir():
        raise ValueError(f"config directory not found: {root}")
    mapping: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            mapping[p.relative_to(root).as_posix()] = str(p.resolve())
    return mapping


def build_compare_config(
    *,
    agent: str | None = None,
    baseline_agent: str | None = None,
    candidate_agent: str | None = None,
    skill: str | None = None,
    baseline_model: str | None = None,
    candidate_model: str | None = None,
    baseline_config: str | None = None,
    candidate_config: str | None = None,
    task_prompt: str | None = None,
    verify: str | list[str] | None = None,
    task_id: str = "task-1",
    task_title: str | None = None,
    repeats: int = 1,
    sandbox: str = "docker",
    image: str | None = None,
    timeout_seconds: int = 600,
    name: str = "compare",
) -> BenchmarkConfig:
    """Build a 2-variant config from `agentdiff compare` style arguments (TZ §7)."""
    if not task_prompt:
        raise ValueError("task prompt is required (--task)")
    if (
        verify is None
        or (isinstance(verify, str) and not verify.strip())
        or (isinstance(verify, list) and not verify)
    ):
        raise ValueError("verification command is required (--verify)")
    checks: list[CommandCheck] = []
    if isinstance(verify, str):
        checks = [CommandCheck(id="verify", command=verify)]
    else:
        checks = [CommandCheck(id=f"verify-{i + 1}", command=cmd) for i, cmd in enumerate(verify)]

    baseline = AgentVariant(agent="")
    candidate = AgentVariant(agent="")

    if baseline_config or candidate_config:
        if not agent:
            raise ValueError("agent is required with --baseline-config/--candidate-config")
        baseline.agent = agent
        candidate.agent = agent
        if baseline_config:
            baseline.config_files = _dir_mapping(baseline_config)
        if candidate_config:
            candidate.config_files = _dir_mapping(candidate_config)
    elif baseline_agent or candidate_agent:
        if not (baseline_agent and candidate_agent):
            raise ValueError("both --baseline and --candidate agents are required")
        baseline.agent = baseline_agent
        candidate.agent = candidate_agent
    elif agent:
        baseline.agent = agent
        candidate.agent = agent
    else:
        raise ValueError("agent specification required: pass --agent or --baseline/--candidate")

    if skill:
        candidate.skills = [skill]
    if baseline_model:
        baseline.model = baseline_model
    if candidate_model:
        candidate.model = candidate_model

    from agentdiff.config.schema import SandboxConfig

    return BenchmarkConfig(
        version=1,
        benchmark=BenchmarkInfo(name=name, description="ad-hoc comparison"),
        execution=ExecutionConfig(
            sandbox=sandbox, repeats=repeats, timeout_seconds=timeout_seconds
        ),
        sandbox=SandboxConfig(
            image=image or "agentdiff-opencode:local",
            network_mode="unrestricted" if sandbox == "docker" else "disabled",
        ),
        variants={"baseline": baseline, "candidate": candidate},
        tasks=[
            Task(
                id=task_id,
                title=task_title or task_prompt.strip().splitlines()[0][:80],
                prompt=task_prompt,
                verification=checks,  # type: ignore[arg-type]
                timeout_seconds=timeout_seconds,
            )
        ],
        report=ReportConfig(),
    )

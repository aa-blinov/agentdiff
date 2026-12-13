from __future__ import annotations

import os
import random
import re
from pathlib import Path

import yaml
from pydantic import Field, ValidationError

from agentdiff.domain.models import (
    AgentVariant,
    PlanEntry,
    StrictModel,
    Task,
)

_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")


class ConfigError(ValueError):
    """Invalid configuration, with the offending field named in the message."""


def expand_env(text: str, env: dict[str, str] | None = None) -> str:
    environ: dict[str, str] = dict(os.environ) if env is None else env

    def repl(m: re.Match) -> str:
        name = m.group(1) or m.group(2)
        if name not in environ:
            raise ConfigError(f"environment variable {name} is required but not set")
        return environ[name]

    return _ENV_RE.sub(repl, text)


class BudgetConfig(StrictModel):
    max_usd: float | None = None
    max_runs: int | None = None
    max_tokens: int | None = None
    max_duration_seconds: float | None = None
    unknown_cost_policy: str = "allow"  # allow | reject


class ExecutionConfig(StrictModel):
    # Secure by default: containers. Local is an explicit opt-in for trusted
    # repositories only (the agent inherits the host environment).
    sandbox: str = "docker"  # docker (default) | local (explicit opt-in)
    repeats: int = Field(default=1, ge=1)
    parallelism: int = Field(default=1, ge=1)
    timeout_seconds: int = Field(default=600, gt=0)
    randomize_order: bool = False
    # Local sandbox only: run each agent with an empty per-run HOME/USERPROFILE
    # so globally installed skills/configs on the host are not visible (and do
    # not add their weight to the run). Credentials must then come from
    # variant.env, which is exactly the point.
    isolate_profile: bool = False
    # Provision this variant's skills (and profile_files) into the per-run
    # profile home (.agents/skills/<name>/), so the comparison is exactly
    # "clean profile" vs "clean profile + this skill". Requires an isolated
    # profile: isolate_profile in local mode, or the docker sandbox (whose
    # containers are isolated by construction and get the profile mounted).
    provision_skills_to_profile: bool = False
    budget: BudgetConfig = Field(default_factory=BudgetConfig)


class NetworkConfig(StrictModel):
    mode: str = "disabled"  # disabled | unrestricted | restricted


class SandboxConfig(StrictModel):
    image: str | None = None
    cpus: float | None = None
    memory: str | None = None
    home: str = "/home/node"  # container home directory (docker profile mount target)
    user: str | None = None  # container user; defaults to the workspace owner
    network_mode: str = "disabled"  # disabled | unrestricted | restricted
    network: NetworkConfig = Field(default_factory=NetworkConfig)
    setup: list[str] = Field(default_factory=list)

    def model_post_init(self, __context=None, /) -> None:
        # Accept both `network: {mode: ...}` (documented form) and `network_mode:`.
        if self.network.mode != "disabled":
            self.network_mode = self.network.mode
        if self.network_mode not in ("disabled", "unrestricted", "restricted"):
            raise ConfigError(
                f"sandbox.network.mode: unsupported value {self.network_mode!r} "
                "(expected disabled, unrestricted or restricted)"
            )


class GateConfig(StrictModel):
    metric: str
    relative_to: str = "baseline"
    min_delta_percentage_points: float | None = None
    max_ratio: float | None = None


class EvaluationConfig(StrictModel):
    gates: list[GateConfig] = Field(default_factory=list)


class ReportConfig(StrictModel):
    formats: list[str] = Field(default_factory=lambda: ["markdown", "json"])


class BenchmarkInfo(StrictModel):
    name: str
    description: str | None = None


class BenchmarkConfig(StrictModel):
    version: int = 1
    benchmark: BenchmarkInfo
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)
    sandbox: SandboxConfig = Field(default_factory=SandboxConfig)
    variants: dict[str, AgentVariant]
    tasks: list[Task]
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)
    report: ReportConfig = Field(default_factory=ReportConfig)

    def model_post_init(self, __context=None, /) -> None:
        if self.version != 1:
            raise ConfigError(f"unsupported config version: {self.version} (expected 1)")
        if self.execution.sandbox not in ("local", "docker"):
            raise ConfigError(
                f"execution.sandbox: unsupported value {self.execution.sandbox!r} (expected 'local' or 'docker')"
            )
        if self.execution.sandbox == "docker" and not self.sandbox.image:
            raise ConfigError("sandbox.image: required when execution.sandbox is 'docker'")
        if self.execution.sandbox == "docker" and self.execution.isolate_profile:
            raise ConfigError(
                "execution.isolate_profile: applies to the local sandbox only; "
                "docker containers are isolated by construction"
            )
        if self.execution.provision_skills_to_profile and (
            self.execution.sandbox == "local" and not self.execution.isolate_profile
        ):
            raise ConfigError(
                "execution.provision_skills_to_profile: requires an isolated profile; "
                "set execution.isolate_profile: true (local) or use sandbox: docker"
            )
        if not self.variants:
            raise ConfigError("variants: at least one variant is required")
        if not self.tasks:
            raise ConfigError("tasks: at least one task is required")
        ids = [t.id for t in self.tasks]
        if len(set(ids)) != len(ids):
            raise ConfigError("tasks: duplicate task id")
        for name, v in self.variants.items():
            if (
                v.profile_files
                and self.execution.sandbox == "local"
                and not self.execution.isolate_profile
            ):
                raise ConfigError(
                    f"variants.{name}.profile_files: requires execution.isolate_profile "
                    "(local) or the docker sandbox"
                )
            if v.agent not in ("fake", "opencode", "codex", "claude-code", "claude", "generic"):
                raise ConfigError(f"variants.{name}.agent: unsupported agent {v.agent!r}")


def load_config_text(text: str, env: dict[str, str] | None = None) -> BenchmarkConfig:
    expanded = expand_env(text, env)
    try:
        data = yaml.safe_load(expanded)
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("config: top level must be a mapping")
    try:
        return BenchmarkConfig.model_validate(data)
    except ValidationError as exc:
        parts = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err["loc"]) or "(root)"
            parts.append(f"{loc}: {err['msg']}")
        raise ConfigError("; ".join(parts)) from exc
    except ConfigError:
        raise


def load_config(source: str | Path, env: dict[str, str] | None = None) -> BenchmarkConfig:
    # `source` may be a filesystem path or raw YAML text. Statting raw text as a
    # path raises OSError(ENAMETOOLONG) on Linux for long documents, so only treat
    # short, newline-free, .yaml/.yml-suffixed strings as candidate paths.
    text = str(source)
    if "\n" not in text and len(text) < 4096:
        path = Path(text)
        if path.suffix in (".yaml", ".yml"):
            try:
                if path.exists():
                    return load_config_text(path.read_text(encoding="utf-8"), env)
            except OSError:
                pass
    return load_config_text(text, env)


def plan_matrix(cfg: BenchmarkConfig, seed: int | None = None) -> list[PlanEntry]:
    plan = [
        PlanEntry(task_id=t.id, variant_name=name, repeat=r)
        for t in cfg.tasks
        for name in cfg.variants
        for r in range(cfg.execution.repeats)
    ]
    if cfg.execution.randomize_order:
        random.Random(seed).shuffle(plan)
    return plan

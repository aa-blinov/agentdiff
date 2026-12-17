from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=False)


class RunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"  # all required checks passed
    FAILED = "failed"  # agent ran, required checks failed (unsuccessful, not invalid)
    TIMEOUT = "timeout"
    ERROR = "error"  # infrastructure / agent execution failure (invalid run)
    CANCELLED = "cancelled"
    BUDGET_EXCEEDED = "budget_exceeded"
    SKIPPED = "skipped"


class MetricSource(StrEnum):
    REPORTED = "reported"
    OBSERVED = "observed"
    DERIVED = "derived"
    ESTIMATED = "estimated"
    UNAVAILABLE = "unavailable"


CheckRole = Literal["general", "fail_to_pass", "pass_to_pass"]


class CommandCheck(StrictModel):
    kind: str = "command"
    id: str
    command: str
    required: bool = True
    timeout_seconds: int | None = None
    # SWE-bench-style basket: fail_to_pass checks must fail at base_commit and
    # pass after a correct solution; pass_to_pass checks must pass in both.
    # Validated by `agentdiff validate --controls`.
    role: CheckRole = "general"


class FileCheck(StrictModel):
    kind: str = "file"
    id: str
    path: str
    mode: str = "exists"  # exists | absent | contains | not_contains
    contains: str | None = None
    required: bool = True
    role: CheckRole = "general"


class GitDiffCheck(StrictModel):
    kind: str = "git_diff"
    id: str
    forbidden_paths: list[str] = Field(default_factory=list)
    forbid_test_deletion: bool = False
    required: bool = True
    role: CheckRole = "general"


Check = CommandCheck | FileCheck | GitDiffCheck


class Task(StrictModel):
    id: str
    title: str
    prompt: str
    base_commit: str = "HEAD"
    setup_commands: list[str] = Field(default_factory=list)
    verification: list[Check] = Field(default_factory=list)
    timeout_seconds: int | None = None
    tags: list[str] = Field(default_factory=list)
    category: str | None = None
    # Files overlaid onto the workspace AFTER the agent finishes and BEFORE
    # verification (hidden tests / tamper-proof evaluator files). dest -> source path.
    eval_files: dict[str, str] = Field(default_factory=dict)
    # Control patches used only by `agentdiff validate --controls` (never during
    # agent runs): reference_patch is a correct solution that must turn every
    # required check green; faulty_patch is applied on top of it and must break
    # at least one fail_to_pass check (a mutant/discrimination control).
    reference_patch: str | None = None
    faulty_patch: str | None = None


class AgentVariant(StrictModel):
    agent: str
    model: str | None = None
    reasoning_effort: str | None = None
    skills: list[str] = Field(default_factory=list)
    mcp_servers: list[str] = Field(default_factory=list)
    # Extra instruction/config files copied into the workspace before the run. dest -> source.
    config_files: dict[str, str] = Field(default_factory=dict)
    # Files copied into the per-run profile home (dest relative to the profile
    # root). Use for auth files forwarded from the host, e.g.
    # ".local/share/opencode/auth.json": ~/.local/share/opencode/auth.json.
    # Provisioned into the per-run Docker profile home at runtime.
    profile_files: dict[str, str] = Field(default_factory=dict)
    env: dict[str, str] = Field(default_factory=dict)
    extra: dict = Field(default_factory=dict)


class TokenUsage(StrictModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    cache_creation_tokens: int = 0
    reasoning_tokens: int = 0

    @property
    def total(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cached_input_tokens
            + self.cache_creation_tokens
            + self.reasoning_tokens
        )


class CheckResult(StrictModel):
    id: str
    kind: str
    passed: bool
    required: bool = True
    exit_code: int | None = None
    output_tail: str = ""
    duration_seconds: float = 0.0
    role: str = "general"


class PlanEntry(StrictModel):
    task_id: str
    variant_name: str
    repeat: int

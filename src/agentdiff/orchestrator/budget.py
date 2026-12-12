from __future__ import annotations

import time

from agentdiff.agents.base import AgentCapabilities
from agentdiff.config.schema import BenchmarkConfig, BudgetConfig


class BudgetExceededError(RuntimeError):
    pass


class BudgetRejectedError(RuntimeError):
    pass


class BudgetTracker:
    """Tracks spend across runs. Unknown cost is never treated as zero (TZ §17)."""

    def __init__(self, budget: BudgetConfig):
        self.budget = budget
        self.started_at = time.time()
        self.spent_usd = 0.0
        self.known_cost_runs = 0
        self.total_tokens = 0
        self.completed_runs = 0

    def preflight(
        self,
        cfg: BenchmarkConfig,
        planned_runs: int,
        capabilities: dict[str, AgentCapabilities],
        prices: dict | None,
    ) -> None:
        b = self.budget
        if b.max_runs is not None and planned_runs > b.max_runs:
            raise BudgetExceededError(
                f"planned runs ({planned_runs}) exceed budget.max_runs ({b.max_runs})"
            )
        if b.unknown_cost_policy == "reject":
            for name, variant in cfg.variants.items():
                caps = capabilities.get(name)
                if caps is not None and caps.cost_reporting:
                    continue
                if variant.model and prices and variant.model in prices:
                    continue
                if variant.agent == "fake":
                    raise BudgetRejectedError(
                        f"variant {name!r}: cost is unknown and unknown_cost_policy=reject; "
                        "provide pricing for the model or set unknown_cost_policy=allow"
                    )
                raise BudgetRejectedError(
                    f"variant {name!r}: adapter does not report cost and no pricing "
                    f"for model {variant.model!r}; unknown_cost_policy=reject"
                )

    def record(self, run: dict) -> None:
        self.completed_runs += 1
        cost = run.get("cost_usd")
        if cost is not None:
            self.spent_usd += float(cost)
            self.known_cost_runs += 1
        tokens = run.get("tokens") or {}
        total = run.get("total_tokens")
        if total is None and isinstance(tokens, dict):
            total = tokens.get("total")
        if total:
            self.total_tokens += int(total)

    def exceeded_reason(self) -> str | None:
        b = self.budget
        if b.max_usd is not None and self.known_cost_runs and self.spent_usd > b.max_usd:
            return f"budget exceeded: spent ${self.spent_usd:.4f} > max_usd ${b.max_usd}"
        if b.max_tokens is not None and self.total_tokens > b.max_tokens:
            return f"budget exceeded: tokens {self.total_tokens} > max_tokens {b.max_tokens}"
        if b.max_duration_seconds is not None:
            elapsed = time.time() - self.started_at
            if elapsed > b.max_duration_seconds:
                return (
                    f"budget exceeded: elapsed {elapsed:.1f}s > "
                    f"max_duration_seconds {b.max_duration_seconds}"
                )
        if b.max_runs is not None and self.completed_runs >= b.max_runs:
            return f"budget exceeded: completed runs {self.completed_runs} >= max_runs {b.max_runs}"
        return None

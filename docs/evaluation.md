# Evaluation

Objective checks only — no LLM-as-a-judge. A run succeeds when **every required check**
passes (`succeeded`); checks passing/failing is data, infrastructure failures are
classified separately (`error` = invalid run, `timeout` = unsuccessful run).

Check kinds:

| Kind | Fields | Semantics |
|---|---|---|
| `command` | `command`, `required`, `timeout_seconds` | shell command in workspace; exit 0 = pass |
| `file` | `path`, `mode` (exists/absent/contains/not_contains), `contains` | filesystem assertions |
| `git_diff` | `forbidden_paths`, `forbid_test_deletion` | guards over the captured diff |

Order of operations per run: prepare workspace → setup commands → overlay variant
config/skills → agent run → capture diff (`changes.patch`) → overlay `eval_files`
(hidden tests) → run checks. The evaluator therefore cannot be influenced by files the
agent planted at evaluator paths, and attempts to modify tests are visible in the diff
(and blockable via `git_diff` checks).

Quality gates (config `evaluation.gates`, evaluated after the experiment; violation →
exit code 1):

```yaml
evaluation:
  gates:
    - metric: success_rate        # delta in percentage points vs baseline
      relative_to: baseline
      min_delta_percentage_points: -5
    - metric: estimated_cost_usd  # ratio vs baseline; unknown cost fails the gate loudly
      relative_to: baseline
      max_ratio: 1.10
```

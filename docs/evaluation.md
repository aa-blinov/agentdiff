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

Every check also carries a `role` (`general` by default, `fail_to_pass`, or
`pass_to_pass`), SWE-bench style: `fail_to_pass` checks must fail at
`base_commit` and pass after a correct solution, `pass_to_pass` checks must
pass in both. Roles do not change scoring (success still requires every
`required` check); they make the suite's discrimination explicit and auditable.

Order of operations per run: prepare workspace → setup commands → overlay variant
config/skills → agent run → capture diff (`changes.patch`) → restore agent-edited
test files to `base_commit` → overlay `eval_files` (hidden tests) → run checks.
The evaluator therefore cannot be influenced by files the agent planted at evaluator
paths, attempts to modify tests stay visible in the captured diff, and (unless
`execution.scrub_test_edits: false`) test edits are rolled back before scoring.

## Reliability controls (`agentdiff validate --controls`)

Before trusting a task in an A/B comparison, validate its checks discriminates:

- **base control**: every `fail_to_pass` check must fail and every
  `pass_to_pass` check must pass at `base_commit` (hidden `eval_files`
  overlaid). A task with no `fail_to_pass` check is a problem.
- **reference control** (optional, `task.reference_patch`): after applying the
  reference patch, every required check must pass.
- **faulty control** (optional, `task.faulty_patch`, requires
  `reference_patch`): applied on top of the reference, at least one
  `fail_to_pass` check must fail. A faulty variant that survives the suite
  means the suite is too weak; add a targeted check for the broken clause.

Controls run in throwaway Docker workspaces, never involve an agent, and exit
non-zero listing every violated control. Each control is repeated
(`--controls-repeats`, default 2) and outcomes must be consistent in every
repeat, so a flaky check cannot land in a basket by luck. They validate the
*task*, not any variant: fix or discard a task whose controls fail instead of
recording it as a variant loss. Note that a suite can still be over-specified
(hidden asserts that do not follow from the visible prompt); read every hidden
assert against the prompt before running. Experiment manifests also record
the design (`paired_tasks_planned` and a conservative planning MDE), so a
weak design stays visible in the permanent record, not just in terminal output.

## Auto-eval: agent-proposed criteria, frozen before measurement

`agentdiff autoeval` closes the loop when a task has no trusted checks yet
(the config still needs at least the task's own `verification` field to load;
it is replaced by the frozen set for measurement):

1. **Propose**: an agent (by default the candidate variant, `--propose-from`
   to pick another) reads the task and workspace/skill files in a throwaway
   Docker workspace and writes `criteria.json`: deterministic `command`/`file`
   checks only (max 8, sanitized: no absolute/`..` file paths, no destructive
   commands). Or pass `--criteria-file` to supply the proposal yourself.
2. **Filter by stability**: each criterion is executed
   `--stability-repeats` times (default 2) on the untouched base and on a
   pilot solution (the candidate's pilot run, or `reference_patch` when set).
   A criterion survives only if it fails at base every time and passes on the
   pilot every time. Weak, impossible, flaky and unsafe criteria are dropped
   with reasons; if nothing survives, autoeval aborts before any paid run.
3. **Freeze**: survivors become `required` + `fail_to_pass` checks in a clone
   of the config. Measured agents never see them: they exist only in harness
   config, workspaces are fresh, and hidden `eval_files` still overlay after
   diff capture.
4. **Measure in rounds**: this is the point of the loop. Criteria are
   proposed and filtered once, then the whole solution is re-run `--rounds`
   times (default 3, `--repeats` per round) against that single frozen suite;
   nothing about the suite changes between rounds. The output lists
   proposed/stable/dropped criteria per task, the paired delta per round, and
   a `pooled` aggregate over every measured run under the same criteria;
   `stable_conclusion` is true only when every round's delta keeps the same
   sign. This checks measurement stability, not statistical power: the usual
   paired-task floor and MDE reading still apply.

Caveat: criteria proposed by the same agent family that is being measured can
be self-serving, which is exactly why proposal is separated from measurement
by the stability filter and the freeze. For high-stakes verdicts, propose
with `--propose-from baseline` or a human-written `--criteria-file`, and
review survivors before trusting the delta.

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

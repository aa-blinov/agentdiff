# Methodology & statistics

Coding agents are nondeterministic; AgentDiff is built to not overclaim.

- **Repeats & pairing** — `execution.repeats` runs each task×variant multiple times.
  Variants are compared *paired by task* (same task, same base commit), reported as the
  mean success-rate delta in percentage points.
- **Insufficient evidence** — with fewer than 3 paired tasks the report carries:
  *"Insufficient evidence to establish a reliable improvement."* No universal score is
  invented; quality and cost are reported separately.
- **Invalid vs unsuccessful** — `error`/`cancelled`/`skipped` runs (sandbox prep,
  adapter crash, missing binary) are excluded from success-rate denominators but always
  counted (`n_invalid`). `failed` (checks failed) and `timeout` are unsuccessful valid runs.
- **Uncertainty** — per-variant success rates carry a Wilson 95% interval; durations
  report median/mean (p95 once n≥5).
- **Paired test** — with one valid run per task per variant the delta is tested with
  the two-sided exact McNemar test on discordant pairs, which is the correct test for
  paired binary outcomes and does not rely on the chi-square approximation at small n.
  With repeats, task-level success rates are compared and the delta gets a percentile
  bootstrap interval resampled over tasks (2000 resamples, fixed seed), so repeats are
  not counted as independent observations.
- **Reliable checks before runs** — a task's suite only measures a skill if it
  discriminates: `agentdiff validate --controls` runs throwaway Docker
  workspaces proving every `fail_to_pass` check fails at `base_commit`, every
  `pass_to_pass` check passes there, the optional `reference_patch` turns
  required checks green, and the optional `faulty_patch` (a plausible broken
  variant applied on top of the reference) breaks at least one `fail_to_pass`
  check. SWE-bench's resolved definition (F2P + P2P conjunction) and its
  execution validation come from Jimenez et al. (arXiv:2310.06770); weak-test
  false positives and their strengthening from EvalPlus
  (arXiv:2305.01210). Agent edits to test files are also rolled back before
  scoring (`execution.scrub_test_edits`, default on; the captured diff still
  records them), so tampering cannot manufacture a pass.
- **Detectable effect size** — the report shows `mde_pp`: the minimum
  detectable paired delta (alpha 0.05, power 0.8) implied by the observed
  per-task delta variance (Miller, arXiv:2411.00640). Repeats shrink only the
  within-task component, so tasks, not runs, are the effective sample size.
  The 3-paired-task floor above is a refusal-to-claim rule, not statistical
  power: a non-significant delta inside a wide interval means "collect more
  tasks", not "the skill does nothing". `agentdiff validate` also prints a
  conservative planning MDE for the planned task count (assumed per-task SD
  50 pp) so an underpowered design is visible before runs are paid for.
- **Ceiling and floor diagnosis** — if the baseline passes every paired task,
  the paired summary is marked uninformative with a ceiling-effect diagnosis:
  that task set cannot show an improvement, only a regression, no matter how
  many repeats are added (repeats are not tasks). A baseline at 0% is a floor:
  only an improvement can be measured there. Tasks for skill comparisons
  therefore need headroom: the baseline agent should pass some but not all of
  them, which is exactly what a small pilot shows before the main runs.
- **One unambiguous verdict** — every summary carries a skill verdict derived
  mechanically from the paired evidence: `HELPS`/`HURTS` only when the paired
  interval separates from zero, `NO RELIABLE EFFECT` when it does not,
  `INSUFFICIENT EVIDENCE` below three paired tasks, and `UNMEASURED (ceiling
  effect)` when the baseline passes everything. The verdict block also lists
  per-criterion flips (which checks the skill actually turned from fail to
  pass or back), skill overlay files present in candidate diffs, and paired
  token/time deltas, so how the skill changed behaviour is visible without
  guessing from totals.
- **Multiple comparisons** — when several tasks or gates are tested, `holm_adjust`
  applies the Holm-Bonferroni step-down correction. Per-run p-values are reported
  unadjusted and labelled as such.
- **Cost honesty** — cost is `reported` (agent-provided), `estimated` (tokens × your
  pricing table), or `unavailable`. Unknown is never zero. Cost-per-success is reported
  alongside total cost; failed runs are not silently dropped from totals.
- **Tokens** — cumulative usage events (running totals) are detected and aggregated by
  max-per-field, never double-summed. Missing per-run token data stays `null`, and
  coverage (`tokens_known_runs`, `cost_known_runs`) is shown in summaries.
- **Randomization** — `execution.randomize_order` shuffles the run plan (seeded in tests).

## Sandbox isolation caveat for skill tests

Between variants, isolation is structural: each run gets its own workspace and only
the candidate receives skill/config overlays (asserted by
`test_skill_is_delivered_only_to_candidate_workspace`).

Isolation is by construction: agents always run in Docker containers (there is
no host/local execution mode). The container sees only the workspace mount, the
variables in `variant.env`, and the per-run profile entries AgentDiff provisions
(`provision_skills_to_profile` / `profile_files`); host skills are absent unless
baked into the image. This matters for skill tests: agent CLIs that discover
*globally installed* skills/configs (e.g. OpenCode reads
`~/.agents/skills` and `~/.config/opencode/skills`) would otherwise leak the
candidate's advantage into the baseline. That leak was found in run 1 of
`examples/skill-comparison-real/`, and Docker-only execution removes the whole
class of problem: credentials must come from `variant.env` or explicit
`profile_files`, never from the host profile the agent never sees.

## Git discovery

`agentdiff discover --since 90d --limit 20` mines history for fix-like commits
(single-parent, non-lockfile, non-docs, bounded size), extracts changed tests, and
suggests a verification command. Prompts are built from the commit subject/body only —
never the gold patch. `--validate` performs fail-to-pass validation (check fails at the
parent, passes at the fix commit) in throwaway copies; unvalidated candidates are marked
`unverified`. Nothing is written to disk unless `--output DIR` is given.

## Sources behind the design choices

Only methods actually implemented in the harness are listed. For each one, the
specific function and its tests are named so the claim can be checked in code.
The landing page shows four of these; full references are kept here.

1. Jimenez, C. E. et al. "SWE-bench: Can Language Models Resolve Real-World GitHub
   Issues?" ICLR 2024; arXiv:2310.06770. — Tasks built from real GitHub issues and PRs
   with fail-to-pass tests. Basis for `discover`, test-defined success, and the
   `fail_to_pass`/`pass_to_pass` check roles proven by `validate --controls`.
2. Chen, M. et al. "Evaluating Large Language Models Trained on Code." arXiv:2107.03374,
   2021 (HumanEval). — Functional correctness by executing unit tests over repeated
   samples. Basis for repeats and reported denominators.
3. Wilson, E. B. "Probable Inference, the Law of Succession, and Statistical Inference."
   Journal of the American Statistical Association, 1927. — Wilson score interval for a
   binomial proportion; used for every success-rate CI95 (well-behaved at small n,
   where the normal approximation is not).
4. Dietterich, T. G. "Approximate Statistical Tests for Comparing Supervised
   Classification Learning Algorithms." Neural Computation 10(7):1895–1923, 1998.
   doi:10.1162/089976698300017197. — Paired comparisons require paired tests with
   correctly estimated variance. Basis for paired-by-task deltas and for refusing a
   superiority claim on insufficient paired data.
5. Georges, A., Buytaert, D. & Eeckhout, L. "Statistically Rigorous Java Performance
   Evaluation." ACM SIGPLAN Notices 42(10):57–76, 2007.
   doi:10.1145/1297105.1297033. — Repeat, warm up, report medians/intervals, never one
   run. Basis for repeats, median/p95 durations, and the setup/agent/evaluation
   wall-clock split.
6. McNemar, Q. "Note on the Sampling Error of the Difference Between Correlated
   Proportions or Percentages." Psychometrika 12(2):153–157, 1947.
   doi:10.1007/BF02295996. — Exact test for paired binary outcomes; used for the
   single-run paired comparison.
7. Holm, S. "A Simple Sequentially Rejective Multiple Test Procedure." Scandinavian
   Journal of Statistics 6(2):65–70, 1979. — Family-wise error control across tasks and
   gates.
8. Efron, B. & Tibshirani, R. J. "An Introduction to the Bootstrap." Chapman & Hall,
   1993. doi:10.1201/9780429246593. — Percentile bootstrap interval for the paired
   delta when repeats make the exact test inapplicable.
9. Liu, J. et al. "Is Your Code Generated by ChatGPT Really Correct? Rigorous
   Evaluation of Large Language Models for Code Generation." arXiv:2305.01210,
   2023 (EvalPlus). — Weak tests pass wrong code at scale (expanding HumanEval
   tests 80x cuts pass@k by up to 28.9% and reorders models). Basis for
   discrimination controls: a suite is trusted only after it fails at base,
   passes on a reference, and breaks on a faulty variant
   (`validate_task_controls`, `tests/unit/test_controls.py`).
10. Miller, E. "Adding Error Bars to Evals: A Statistical Approach to Language
    Model Evaluations." arXiv:2411.00640, 2024. — Tasks are the sample,
    repeats only shrink within-task variance; report paired differences with
    power analysis. Basis for `mde_pp`/`planning_mde_pp`
    (`metrics/stats.py`), the ceiling/floor informativeness diagnosis, and
    refusing verdicts on underpowered designs.
11. Probe-to-Generate authors. "Probe to Generate: Program Variant-Guided Test
    Augmentation for Repository-Level Repair Benchmarks." arXiv:2604.01518,
    2026; and Mutation-Guided Unit Test Generation (MUTGEN), arXiv:2506.02954,
    2025. — Coverage is not strength (100% coverage at 4% mutation score);
    keep a test only if it passes on the reference, fails on a surviving
    faulty variant, and is stable under behaviour-preserving changes. Basis
    for autoeval stability filtering: proposed criteria must fail at base and
    pass on the pilot solution in every repeat
    (`orchestrator/autoeval.py`, `tests/unit/test_autoeval.py`).
12. Zheng, L. et al. "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena."
    arXiv:2306.05685, 2023. — LLM judges carry position, verbosity and
    self-preference biases, strongest exactly when answers are close.
    Basis for the deliberate absence of an LLM judge: scoring stays with
    executable checks, and autoeval proposals go through the same stability
    filter instead of being trusted by construction.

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

From the host, isolation depends on the mode:

- **Local, default**: the agent inherits the host environment, including the real
  `HOME`/`USERPROFILE`. Agent CLIs that discover *globally installed* skills/configs
  (e.g. OpenCode reads `~/.agents/skills` and `~/.config/opencode/skills`) can
  therefore leak the candidate's advantage into the baseline — found in run 1 of
  `examples/skill-comparison-real/`.
- **Local with `execution.isolate_profile: true`**: each run gets an empty per-run
  profile directory as `HOME`/`USERPROFILE`, so global skills and configs are not
  visible. Verified by probe: `global_skill` flips from `True` to `False`.
  Credentials then must come from `variant.env`, which is the point. This is not a
  security boundary: the process still runs on the host with the rest of the
  environment and network.
- **Docker**: isolated by construction. The container sees only the workspace mount,
  the variables in `variant.env`, and the per-run profile entries AgentDiff
  provisions (`provision_skills_to_profile` / `profile_files`); host skills are absent
  unless baked into the image. Docker is the default sandbox; local mode is an
  explicit opt-in and emits a warning event on every run.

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
   with fail-to-pass tests. Basis for `discover` and for test-defined success.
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

# Changelog

## 1.0.0 — 2026-12-13

Production-readiness release. No breaking API changes since 0.3.0; the work is
verification depth and release infrastructure.

- Type checking: mypy clean over the whole `src/agentdiff` tree (43 files), enforced
  in CI. Fixed in the process: `expand_env` typing, runner typing in `RunContext`,
  a float/int payload mix in event conversion, and cost typing in the orchestrator.
- Coverage gate: CI runs the suite with coverage and fails below 80%
  (measured 85% at introduction).
- Property-based statistics tests (Hypothesis): McNemar symmetry/bounds, Wilson
  containment, Holm monotonicity, bootstrap invariants, token aggregation and cost
  linearity. Found and fixed a floating-point residue in the Wilson lower bound
  at zero successes.
- Removed the superseded pre-runner Docker helper module; `doctor` now uses the
  single runner implementation.
- Fixed tree removal on Python 3.11/Windows (read-only git objects).
- `publish.yml`: PyPI trusted-publishing workflow (OIDC). One-time setup is
  documented in the workflow header; publishing itself is manual.
- Site: third recorded experiment (clean Docker harness, provisioned profile) added
  to the evidence table.

## 0.3.0 — 2026-12-13

- Docker is now the default sandbox; local mode is an explicit trusted-only opt-in
  and records a warning event on every run.
- Profile provisioning: `execution.provision_skills_to_profile` copies a variant's
  skills into its per-run profile home (`.agents/skills/<name>/`), and
  `variant.profile_files` forwards host files (for example auth) into the profile.
  The comparison is then clean profile vs clean profile + one skill. Docker mounts
  only the provisioned subtrees; host credentials still arrive only via
  `variant.env` or explicit `profile_files`.
- `docker/Dockerfile.opencode`: clean harness image with pinned OpenCode 2.5.1.
  Fixes model resolution failures caused by whole-home profile mounts shadowing the
  harness model catalog cache.
- Fix tree removal on Python 3.11/Windows (read-only git objects).

## Unreleased

- `execution.isolate_profile: true` (local sandbox): each run gets an empty per-run
  `HOME`/`USERPROFILE`, so globally installed skills and configs on the host are not
  visible to the agent and cannot contaminate the baseline. Docker mode was already
  isolated by construction. Probe-verified: host skill visibility flips True -> False.
- Example: real caveman skill A/B test under `examples/skill-comparison-caveman/`
  (file task: no effect by the skill's own persisted-text rule; chat task: output
  tokens roughly halved when applied, activation unreliable).

## 0.2.2 - 2026-12-13

- Do not resolve the workspace path in `DockerRunner.__init__`; resolution now happens
  in `to_engine_path`, so drive-letter paths reach the WSL translation intact.

## 0.2.1 — 2026-12-13

- Run containers as the workspace owner (`os.getuid()/getgid()` on POSIX) so
  bind-mounted writes work on CI runners and multi-user hosts.
- Fix `to_engine_path` for drive-letter paths when the host is not Windows, found by
  the Linux CI run.

## 0.2.0 — 2026-12-13

- Docker sandbox execution: agent, setup and verification commands run in a throwaway
  container per run (non-root, all capabilities dropped, no-new-privileges, no Docker
  socket, PID/memory/CPU limits, workspace-only mount, explicit environment allowlist).
  Network policy is enforced: `none`, `bridge`, or an internal network for `restricted`.
- `AGENTDIFF_DOCKER_CLI` for hosts whose Docker client drops container stdout (WSL
  daemon on Windows), with automatic `/mnt/<drive>` path translation.
- Paired statistics: exact McNemar test for single-run comparisons, percentile
  bootstrap over tasks for repeated runs, Holm-Bonferroni adjustment, risk difference.
- Real Docker integration tests (skipped without a daemon) covering mount isolation,
  environment allowlist, disabled networking and a full experiment inside a container.
- README, docs and site updated with the Docker model and the new references.

## Unreleased

- Redesign the GitHub Pages site as a specification sheet: results table as proof in
  the first viewport, self-hosted Libre Franklin and JetBrains Mono, scientific
  foundations section with verified references.
- Rewrite README for release: problem statement, real demo output, honest limitations.
- Add PRODUCT.md, DESIGN.md and a generated example HTML report (docs/example-report.html).

## 0.1.1 — 2026-12-13

- Fix `load_config` treating raw YAML text as a filesystem path, which raised
  `OSError: File name too long` on Linux (found by CI; CLI paths were unaffected).

## 0.1.0 — 2026-12-13

First working release:

- CLI: `init`, `doctor`, `validate`, `schema`, `run`, `compare`, `results`, `show`,
  `report`, `badge`, `rerun`, `resume`, `discover`, `clean`.
- Strict YAML config (Pydantic, env expansion, JSON Schema), task×variant×repeat planning.
- Local sandbox with fresh-history workspaces; normalized JSONL events; SQLite storage;
  immutable redacted manifests; budget tracking; resume/rerun.
- Adapters: OpenCode and Codex (verified CLI shapes), generic argv templates,
  deterministic `fake` for tests, Claude Code detection (headless unverified → generic).
- Objective evaluation (command/file/git-diff checks, hidden eval-file overlay),
  quality gates with CI exit codes.
- Reports: self-contained HTML, Markdown, JSON, CSV, SVG badges.
- Git-history benchmark discovery with fail-to-pass validation.

Known limitations are listed in README.md "Limitations".

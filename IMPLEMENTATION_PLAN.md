# AgentDiff — implementation plan (TDD)

> Historical plan and verification log. The product has since moved to
> Docker-only execution (no local/host mode), reliability controls
> (`validate --controls`, F2P/P2P roles, test-edit scrubbing, MDE) and
> auto-eval rounds; see `CHANGELOG.md` (Unreleased) and `docs/`. Statements
> below about local mode describe the state at the time they were written.

Verified in environment (Phase 0, 2026-12-12):
- Python 3.14.4, uv 0.8.8, git 2.54, Docker 29.2, opencode v2.5.1, codex-cli 0.172.0. `claude` binary: absent.
- `opencode run --format json --auto --model <provider/model> <message>` (from `--help`).
- `codex exec --json -m <model> -C <dir> -s workspace-write` (from `--help`).
- `opencode-go/muse-ember-1.1-free` is listed by `opencode models`.
- Claude Code adapter: detection + command builder only here; headless flags are not
  verified against a local binary. Documented as unverified, never simulated.

Key decisions:
- Modular monolith in `src/agentdiff/` per TZ §24, compact modules.
- stdlib `sqlite3` repository (atomic writes) instead of aiosqlite: fewer deps, same guarantees.
- No hardcoded credentials. Secrets pass only via env allowlist; redacted in artifacts/reports.
- Every step: write tests -> run (red) -> implement -> run (green). No step is claimed done without output.

Steps: 1 config/domain, 2 events/metrics/stats/redaction, 3 evaluation+sandbox,
4 agents (fake/opencode/codex/claude-detect/generic), 5 orchestrator+storage/budget/resume,
6 reporting/badges/gates, 7 git discovery, 8 CLI + e2e, 9 real opencode smoke.

## Verification results (2026-12-13)

- Full suite: `98 passed` (unit + integration + e2e), `ruff check src tests` clean.
  Every step was developed test-first (red -> green); bugs found by tests and fixed:
  secret redaction eating numeric token counts, status overwrite after evaluation,
  Windows read-only workspace deletion, and a UTF-8/cp1251 stdout decoding bug found
  by the real smoke.
- Real-agent smoke (OpenCode + Muse Ember 1.1 Free):
  - `opencode-go` route: provider returned 429 with retry-after ~20000s (both runs
    `error`, correctly classified invalid) — quota, not a tool failure.
  - `openrouter/meta/muse-ember-1.1:free` route (key passed via env only; verified
    absent from all artifacts and state.db): experiment
    `exp_20261212_184954_e20eec` — baseline succeeded (210.6s, 53150 tokens),
    candidate succeeded (97.5s, 54008 tokens), reported cost 0.0 (free model),
    report correctly flags "Insufficient evidence" for 1 paired task.
    Artifacts: %TEMP%/opencode/agentdiff-smoke/repo/.agentdiff/experiments/exp_20261212_184954_e20eec/
- Known limitations (documented, not hidden): docker execution mode refuses loudly
  until wired into the orchestrator; Claude Code headless flags unverified (use the
  generic adapter); local sandbox is not a security boundary.

## Real-skill test (2026-12-12): humanizer-ru

Skill: real `humanizer-ru` v3.32.0 from `~/.agents/skills` (SKILL.md + scan.py).
Task: rewrite a канцелярит announcement preserving all facts; hidden checker via
`eval_files` (fact-lock + HARD BANS), discrimination-tested before the runs.
Agent/model: OpenCode + `openrouter/meta/muse-ember-1.1:free`, repeats=2.

- Exp1 `exp_20261212_190440_f01c00` (shared profile): baseline 2/2 (154K/203K tok,
  34–36s, scanner 92/94); candidate 2/2 (531K/583K tok, 248–307s, scanner 99/94).
  Input scanner score 26/100.
- Found: local sandbox leaks globally installed skills into baseline (host home).
- Exp2 `exp_20261212_191757_b40247` (isolated USERPROFILE): baseline 2/2
  (195K/271K tok, median 127s, scanner 96/92); candidate 1/2 + 1 timeout
  (186K/347K tok, median 361s, scanner 95/92). Report: success delta −50pp,
  paired=1 → insufficient evidence; badge "14% more tokens". No key in artifacts.
- Verdict: no reliable success gain on this task (baseline already clean);
  skill costs ~2–3× tokens, ~5–8× time here. Delivery mechanism is covered by
  `test_skill_is_delivered_only_to_candidate_workspace`. Reproducible setup:
  `examples/skill-comparison-real/`.

## Real-skill test (2026-12-13): caveman

Skill: caveman from JuliusBrussee/caveman @ c5fea1e0b4f1 (`skills/caveman/SKILL.md`,
4.7 KB). Terse chat voice; rule 5 carves out persisted text (files/docs/messages get
plain prose). Agent/model: OpenCode + `openrouter/meta/muse-ember-1.1:free`,
isolated profile, repeats=2, key via env only (verified absent from all artifacts).

- Exp1 `exp_20261213_035231_681877` (file compression, hidden checker ≤55 words,
  ≤4 articles, no filler, all facts): baseline 0/2 (85/98 words, 13/17 articles),
  candidate 0/2 (112/120 words, 18/20 articles). Facts survived everywhere; candidate
  files longer, consistent with the skill's own persisted-text carve-out.
- Exp2 `exp_20261213_035518_71c442` (detailed chat answer, facts checked on file):
  baseline chat 390/388 words (47/39 articles), output tokens 5,700/5,822;
  candidate chat 381/233 words (51/2 articles), output tokens 2,417/2,565.
  Run 003 explicitly applied the skill ("terse chat, plain prose in persisted file
  per its exception rule"); run 002 did not style-shift. Output tokens ~halved in
  both candidate runs; total tokens up (skill loading costs input).
- Verdict: on chat answers the skill cuts output tokens ~2× when applied, activation
  is unreliable (1/2 runs), and file outputs get no benefit by design. Reproducible
  setup: `examples/skill-comparison-caveman/`.

## Docker-first execution + profile provisioning (2026-12-13, v0.3.0)

- `execution.sandbox` defaults to `docker`; local is an explicit opt-in and writes a
  warning event per run.
- `provision_skills_to_profile`: per-run profile home (empty baseline, +skill for
  candidate) via `~/.agents/skills/<name>/`; `variant.profile_files` forwards host
  auth files into the profile. Docker mounts only provisioned profile subtrees into
  the container home (whole-home mounts shadow the harness model catalog cache and
  caused ProviderModelNotFoundError, reproduced and fixed).
- `docker/Dockerfile.opencode`: clean pinned OpenCode 2.5.1 image (v2 installer;
  1.x catalog lacks `openrouter/meta/muse-ember-1.1:free`).
- Real run `exp_20261213_044751_bf2fa0`: 4/4 succeeded in containers, host auth via
  `variant.env` only, no key material in artifacts; candidate output tokens
  2,723/3,727 vs baseline 6,147/5,864.
- Also fixed on the way: Python 3.11/Windows tree removal (`ignore_errors` swallowed
  the chmod retry handler; now bottom-up manual delete).

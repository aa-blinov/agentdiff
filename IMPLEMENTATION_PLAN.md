# AgentDiff — implementation plan (TDD)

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

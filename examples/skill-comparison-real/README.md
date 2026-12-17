# Real-skill test: humanizer-ru (baseline vs candidate)

A complete, reproducible A/B test of a real installed skill with AgentDiff:

- **Skill**: `humanizer-ru` v3.32.0 (real `SKILL.md` + `scripts/scan.py` + references),
  taken from the machine's global skills directory.
- **Agent/model**: OpenCode + `openrouter/meta/muse-ember-1.1:free` (key via env only).
- **Task**: rewrite a канцелярит-heavy Russian announcement (`input.txt`) into plain
  Russian, preserving every fact.
- **Verification (hidden)**: `check_output.py` is overlaid via `eval_files` *after* the
  agent runs. It checks fact preservation and the absence of the skill's HARD BANS
  constructions. Before the experiment it was discrimination-tested: the raw input
  fails, a hand-written clean rewrite passes.
- **Candidate receives the skill** two ways: `variant.skills` (AgentDiff overlay) and
  `config_files` into `.agents/skills/humanizer-ru/` (OpenCode project discovery).

## Isolation caveat (found by the first run)

The first experiment ran before AgentDiff became Docker-only: the agent shared
the host home directory, and OpenCode discovers *globally installed* skills
(`~/.agents/skills`, `~/.config/opencode/skills`), so the baseline could see the
skill too. The second experiment ran with an isolated profile so the baseline
truly had no skill. AgentDiff now always runs agents in Docker containers that
never see the host home, so a clean skill A/B test needs no profile trickery:
the baseline container simply has no skill.

## Recorded results (2026-12-12, this machine)

Input scanner score (skill's own `scan.py`): **26/100**.

Experiment 1 (shared profile — baseline may see the global skill):

| Variant | Runs | Success | Tokens | Median time | Scanner |
|---|---|---|---|---|---|
| baseline | 2 | 2/2 | 154,538 / 203,861 | 34–36 s | 92, 94 |
| candidate +skill | 2 | 2/2 | 531,097 / 583,165 | 248–307 s | 99, 94 |

Experiment 2 (isolated profile — clean A/B), `exp_20261212_191757_b40247`:

| Variant | Runs | Success | Tokens | Median time | Scanner |
|---|---|---|---|---|---|
| baseline | 2 | 2/2 | 195,567 / 271,427 | 127 s | 96, 92 |
| candidate +skill | 2 | 1/2 (1 timeout) | 186,402 / 347,034 | 361 s | 95*, 92 |

\* timeout run still produced an output passing the checker when re-checked post-hoc;
AgentDiff correctly counts engine timeouts as unsuccessful.

Report verdict: success delta −50 pp (exp2) / 0 pp (exp1), paired tasks = 1 →
"Insufficient evidence to establish a reliable improvement." Tokens +14% (exp2,
timeout-capped) to +~170% (exp1); badge for exp2 honestly renders "14% more tokens".
No key material was found in any artifact (checked by pattern search incl. `state.db`).

**Conclusion**: on this task Muse Ember already rewrites cleanly without the skill.
The skill's measurable effect here is cost: roughly 2–3× tokens and 5–8× wall time,
with scanner scores in the same band (92–99) and one timeout. That is a valid
benchmark outcome — the skill may still pay off on harder texts or weaker models,
which is exactly what this harness is for (add tasks until paired ≥ 3).

## Reproduce

```powershell
# 1. repo with input.txt committed (git init + commit)
# 2. point SKILL_DIR / CHECKER in benchmark.yaml at your paths
# 3. build the clean harness image and export the key (expanded into the
#    container via variant.env ${OPENROUTER_API_KEY}; never put the value in YAML):
docker build -f docker/Dockerfile.opencode -t agentdiff-opencode:local docker/
$env:OPENROUTER_API_KEY = "<your key>"
agentdiff run --config benchmark.yaml --json
agentdiff show <experiment-id> --json
# post-hoc deep analysis (skill scanner scores per run):
python analyze.py <experiment-dir> <skill-dir>/scripts/scan.py <checker> analysis.json
```

Note: storing the skill under `variant.skills` also copies it to
`.agentdiff/skills/<name>/` in the workspace (visible in the candidate diff, absent
in baseline diffs — asserted by `test_skill_is_delivered_only_to_candidate_workspace`).

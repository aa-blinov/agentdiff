# Real-skill test: caveman (JuliusBrussee/caveman)

A/B test of a real, popular skill with AgentDiff:

- **Skill**: caveman from JuliusBrussee/caveman (126k stars), `skills/caveman/SKILL.md`
  at commit c5fea1e0b4f1 (2026-12-08). The skill makes chat replies terse: answer
  first, no ceremony or filler, articles optional, every fact kept. It claims roughly
  75% fewer tokens.
- **Agent/model**: OpenCode + `openrouter/meta/muse-ember-1.1:free`, repeats = 2.
  Experiments 1–2 below ran with an isolated host profile at the time; the
  benchmark files in this directory are now Docker-based like experiment 3
  (agents run only in containers, keys via `variant.env`).

## Experiment 1: compress a file (exp_20261213_035231_681877)

Task: rewrite `input.txt` (verbose, 193 words) into `output.txt`.
Hidden checker (`check_output.py`, overlaid via `eval_files`): all facts present,
≤55 words, ≤4 articles, no filler. Discrimination-checked before the runs:
raw input fails, a hand-written caveman text passes.

| Variant | Runs | Checker | Output words | Articles | Total tokens |
|---|---|---|---|---|---|
| baseline | 2 | 0/2 failed (verbose + articles only) | 98, 85 | 17, 13 | 80,972 / 59,796 |
| candidate +skill | 2 | 0/2 failed (verbose + articles only) | 112, 120 | 18, 20 | 80,090 / 82,422 |

All facts survived in all four outputs; only length and articles failed. The candidate
files are *longer* than baseline. That is the skill working as written: its rule 5
carves out anything persisted outside chat (files, docs, messages) and requires plain
prose there. A file-compression task is therefore the wrong target for this skill.

## Experiment 2: answer in chat (exp_20261213_035518_71c442)

Task: explain the HTTP request lifecycle in chat, in detail; the same answer is also
saved to `answer.txt` (checker verifies facts only). Chat text is measured post-hoc
from `events.jsonl`.

| Variant | Runs | Chat words | Chat articles | Output tokens | Total tokens |
|---|---|---|---|---|---|
| baseline | 2 | 390, 388 | 47, 39 | 5,700 / 5,822 | 73,584 / 109,353 |
| candidate +skill | 2 | 381, 233 | 51, 2 | 2,417 / 2,565 | 160,996 / 116,772 |

Findings:

- Output tokens roughly halved in both candidate runs (2.4–2.6K vs 5.7–5.8K), which is
  the metric the skill optimizes. Total tokens went up: loading and applying the skill
  costs input/context tokens.
- Style application was inconsistent: run_003 is unmistakably caveman (233 words,
  2 articles; its chat even states "Applying it — terse chat, plain prose in persisted
  file per its exception rule"), while run_002 answered at baseline verbosity.
- Baseline chats confirm isolation worked ("No SKILL.md files exist in this workspace").
- No key material was found in any artifact of either experiment.

## Conclusion

On file-writing tasks the skill does not help (its own carve-out); on chat answers it
cuts output tokens about 2× when the agent actually applies it, at the price of more
input tokens and unreliable activation. Whether that trade is worth it depends on the
provider's input/output price ratio, which is exactly the kind of question a paired
benchmark answers with numbers instead of a slogan.

## Experiment 3: clean Docker harness, provisioned profile (exp_20261213_044751_bf2fa0)

Same chat task, but everything inside the clean image from
`docker/Dockerfile.opencode` (OpenCode 2.5.1 pinned, no host skills, no host
logins). The candidate's profile is provisioned by AgentDiff
(`provision_skills_to_profile`, skill mounted at `~/.agents/skills/caveman/` inside
the container); the OpenRouter key arrives from the host only via `variant.env`.
Config: `benchmark3.yaml` in this directory.

| Variant | Runs | Chat words | Chat articles | Output tokens | Total tokens |
|---|---|---|---|---|---|
| baseline | 2 | 404, 381 | 34, 43 | 6,147 / 5,864 | 59,027 / 55,341 |
| candidate +skill in profile | 2 | 341, 357 | 39, 67 | 2,723 / 3,727 | 69,265 / 103,001 |

All four runs succeeded. Both candidate runs found the provisioned skill in the
profile home; output tokens again roughly halved versus baseline, while the chat
stayed in full sentences (the prompt asks for a detailed answer, and the skill
itself defers to clarity), so article counts did not drop this time. Two earlier
attempts on the 1.19.x image failed deterministically: its bundled model catalog
lacks `openrouter/meta/muse-ember-1.1:free`, and bind-mounting a whole home
directory shadowed the runtime catalog cache. Pinning the harness version in the
image and mounting only provisioned profile subtrees fixed both.

## Reproduce

1. Download `skills/caveman` from https://github.com/JuliusBrussee/caveman
   and point `SKILL_DIR`/`CHECKER` paths in the benchmark files at your locations.
2. Build the clean harness image and export the key the config references
   (`OPENROUTER_API_KEY` for these files; agents run only in Docker, so the
   baseline cannot see globally installed skills):
   `docker build -f docker/Dockerfile.opencode -t agentdiff-opencode:local docker/`
3. `agentdiff validate --controls` (each suite must discriminate), then
   `agentdiff run --config benchmark.yaml --json` (experiment 1) and
   `agentdiff run --config benchmark2.yaml --json` (experiment 2).
4. Post-hoc analysis: `python analyze.py <experiment-dir> check_output.py analysis.json`
   and `python analyze2.py <experiment-dir> analysis2.json`.

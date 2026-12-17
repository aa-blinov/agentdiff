# Popular skills, measured (top-10 shortlist, all ten)

Ten of the most-starred skill repositories on GitHub were shortlisted by stars at
measurement time. Three were measured end to end in this batch; the first batch
hit the free provider quota partway (hanging model calls, recorded as timeouts)
and the remaining seven are deferred, not hidden. Their configs and checkers exist
in the working notes of the experiment; rerunning them is one command each once
quota allows.

| Skill | Repository | Stars at measurement |
|---|---|---|
| tdd | mattpocock/skills | 345,991 |
| systematic-debugging | obra/superpowers | 337,052 |
| benchmark-methodology | affaan-m/ECC | 322,109 |
| pdf | anthropics/skills | 207,593 |
| ui-ux-pro-max | nextlevelbuilder/ui-ux-pro-max-skill | 163,145 |
| taste-skill | Leonxlnx/taste-skill | 128,844 |
| caveman | JuliusBrussee/caveman | 126,482 |
| accessibility-engineering | addyosmani/agent-skills | 124,454 |
| humanizer | blader/humanizer | 80,105 |
| hallmark | Nutlope/hallmark | 69,879 |

## Full results (all ten)

First three were measured via OpenRouter; the remaining seven via Opencode Go
(the free OpenRouter quota died mid-batch and runs hung with zero events until
the timeout; that failure mode is recorded, not hidden). Caveman reuses its
earlier Docker run (`examples/skill-comparison-caveman`).

| Skill | Task | Baseline | Candidate | Output tokens base to cand | Ratio | Total tokens base to cand |
|---|---|---|---|---|---|---|
| tdd | implement `add`/`clamp` | pass | pass | 1,337 to 2,294 | 1.72x | 67,927 to 137,990 |
| systematic-debugging | fix `totalWithTax` | pass | pass | 1,447 to 1,943 | 1.34x | 104,525 to 158,764 |
| benchmark-methodology | write a RAG benchmark plan | pass | pass | 11,015 to 10,127 | 0.92x | 193,191 to 173,194 |
| pdf | create `report.pdf` from CSV | pass | pass | 2,487 to 5,127 | 2.06x | 97,312 to 349,381 |
| ui-ux-pro-max | landing page for PulseBoard | pass | pass | 14,760 to 24,905 | 1.69x | 99,309 to 842,514 |
| taste-skill | landing page for a bakery | pass | error | 8,161 to 10,154 | 1.24x | 133,376 to 1,149,242 |
| caveman (chat, earlier run) | detailed HTTP explanation | pass (2/2) | pass (2/2) | 12,011 to 6,450 | 0.54x | 114,368 to 172,266 |
| accessibility-engineering | fix a11y in a signup form | pass | pass | 1,533 to 2,650 | 1.73x | 61,350 to 219,022 |
| humanizer | de-corporate a paragraph | pass | pass | 880 to 1,154 | 1.31x | 41,968 to 108,851 |
| hallmark | landing page for a roastery | pass | pass | 14,096 to 12,709 | 0.90x | 140,304 to 1,413,411 |

Nine of ten pass on both sides. Output-token ratios above 1.0 everywhere except
caveman (0.54x), benchmark-methodology (0.92x) and hallmark (0.90x); total tokens
grow in almost every case because skill loading is paid in input tokens. The
taste-skill candidate run ended in an error (the skill asked for web search,
which headless runs cannot answer); its earlier attempt timed out after 12.6M
tokens. Both outcomes are shown as measured. One run per cell: indicative, not
verdicts.

## Measured results (Docker, clean pinned image, repeats = 1)

Model: `openrouter/meta/muse-ember-1.1:free` via OpenCode 2.5.1 in
`agentdiff-opencode:local`. Candidate skills were provisioned into the per-run
profile (`provision_skills_to_profile`); the key arrived only via `variant.env`.
All checkers were discrimination-tested against seed state before running (every
checker fails on the seed repo).

| Skill | Task | Baseline | Candidate | Output tokens base to cand | Ratio | Total tokens base to cand |
|---|---|---|---|---|---|---|
| tdd (mattpocock) | implement `add`/`clamp` per spec | pass | pass | 1,337 to 2,294 | 1.72x | 67,927 to 137,990 |
| systematic-debugging (superpowers) | fix `totalWithTax` | pass | pass | 1,447 to 1,943 | 1.34x | 104,525 to 158,764 |
| benchmark-methodology (ECC) | write a RAG benchmark plan | pass | pass | 11,015 to 10,127 | 0.92x | 193,191 to 173,194 |

Reading: on these three tasks the skills did not change pass/fail. Two of them cost
more output tokens than they saved; the methodology skill is the only one under 1.0.
One run per cell, so treat ratios as indicative.

Reference rows measured earlier with the same harness family (different tasks, shown
on the landing page): humanizer-ru (scanner 26/100 to 92–99; token cost up) and
caveman in Docker (output tokens roughly halved in chat).

## Layout

Each skill directory holds `benchmark.yaml`, the seed `repo/` to commit, and the
hidden `checkers/eval.js` overlaid after the run via `eval_files`.

## Reproduce

```bash
docker build -f docker/Dockerfile.opencode -t agentdiff-opencode:local docker/
export OPENROUTER_API_KEY=...    # for the openrouter/* configs
export OPENCODE_API_KEY=...      # for the opencode-go/* configs
export AGENTDIFF_DOCKER_CLI="wsl -e docker"   # only on hosts where the Windows client drops stdout
agentdiff validate --controls --config examples/skill-comparison-popular/mattpocock/benchmark.yaml
agentdiff run --config examples/skill-comparison-popular/mattpocock/benchmark.yaml --json
```

Point `skills:` at your local copy of the skill directory and `eval_files` at
`checkers/eval.js`.

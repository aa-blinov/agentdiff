# Popular skills, measured (top shortlist, first three)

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
export OPENROUTER_API_KEY=...
export AGENTDIFF_DOCKER_CLI="wsl -e docker"   # only on hosts where the Windows client drops stdout
agentdiff run --config examples/skill-comparison-popular/mattpocock/benchmark.yaml --json
```

Point `skills:` at your local copy of the skill directory and `eval_files` at
`checkers/eval.js`.

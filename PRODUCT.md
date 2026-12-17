# Product

## What it is

AgentDiff is a local, open-source benchmark harness for AI coding agents. It runs the
same task on the same starting code under different configurations (agent, model, Skill,
MCP server, instruction files), scores attempts with the user's own objective checks,
and reports paired statistics (success delta, tokens, time, cost) as terminal tables,
Markdown/JSON/CSV and a self-contained HTML report.

## Audience

Developers and teams choosing coding agents/models/Skills, Skill and MCP authors who
need evidence their extension helps, and researchers running reproducible comparisons.

## Truths that must survive any redesign

- Slogan: "Benchmark your coding agents. Measure what actually works."
- Position: objective evaluation by tests, never an LLM judge; unknown metrics shown
  as unknown, never zero; small samples flagged "Insufficient evidence".
- Reliability is a product feature, not a footnote: F2P/P2P check roles,
  `validate --controls` discrimination proofs, test-edit scrubbing, MDE
  reporting, and `agentdiff autoeval` (agent-proposed criteria, stability
  filter, frozen suite, repeated measurement rounds).
- Verified integrations: OpenCode and Codex CLIs; Claude Code headless unverified.
- Real measured numbers from the humanizer-ru skill experiment (see
  examples/skill-comparison-real): input scanner score 26/100; isolated A/B —
  baseline 2/2 succeeded (467K tokens total, scanner 96/92), candidate 1/2 + 1 timeout
  (533K tokens, scanner 95/92); report experiment exp_20261212_191757_b40247.
  Later Docker-only Ember run (2026-12-17, experiment exp_20261217_191822_e636fc):
  baseline 0/2, candidate 2/2 (+100 pp on one paired task, still
  "Insufficient evidence"), tokens 75K → 383K total.
- Local-first, no telemetry, Apache-2.0, Python 3.11+.
- Honest limitations: execution is Docker-only (the image must contain the agent
  CLI); agent CLIs that discover globally installed skills cannot leak into a
  baseline because containers never see the host home.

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
- Verified integrations: OpenCode and Codex CLIs; Claude Code headless unverified.
- Real measured numbers from the humanizer-ru skill experiment (see
  examples/skill-comparison-real): input scanner score 26/100; isolated A/B —
  baseline 2/2 succeeded (467K tokens total, scanner 96/92), candidate 1/2 + 1 timeout
  (533K tokens, scanner 95/92); report experiment exp_20261212_191757_b40247.
- Local-first, no telemetry, Apache-2.0, Python 3.11+.
- Honest limitations: docker execution not wired yet (fails loudly), local sandbox is
  not a security boundary, global skill discovery leaks into local baseline runs
  unless the agent profile is isolated.

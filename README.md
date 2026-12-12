# AgentDiff

**Benchmark your coding agents. Measure what actually works.**

🌐 Website: <https://aa-blinov.github.io/agentdiff/> · 📦 Release: [v0.1.1](https://github.com/aa-blinov/agentdiff/releases/tag/v0.1.1)

AgentDiff is a local, open-source benchmark harness for AI coding agents. It runs the
*same task* on the *same starting code* under different configurations — a different agent,
model, Skill, MCP server, or set of instructions — then scores every attempt with the same
objective checks (your tests, file checks, diff guards) and produces a reproducible report.

Stop guessing whether the new Skill helps. Measure it.

## Why

You install a Skill, switch models, or rewrite `AGENTS.md`, and have no way to know if
anything actually improved. AgentDiff gives you the pytest-style answer:

- baseline vs candidate, on identical starting commits, in independent workspaces;
- success measured by **your verification commands**, never by an LLM judge;
- tokens, cost, and duration recorded when the agent reports them (unknown is shown as
  unknown, never as zero);
- paired statistics per task, with an explicit "insufficient evidence" note when the
  sample is too small to claim an improvement.

## Demo

```bash
$ agentdiff compare \
    --baseline opencode --baseline-model openrouter/meta/muse-ember-1.1:free \
    --candidate opencode --candidate-model openrouter/meta/muse-ember-1.1:free \
    --candidate-config ./configs/with-agents-md \
    --task "Fix the failing authentication test" \
    --verify "pytest tests/auth -q"

 RESULTS
 Metric             Baseline    Candidate   Delta
 Success rate          0.0%        100.0%   +100.0 pp
 Median duration        42.1s         38.7s     -8.1%
 Total tokens            12.4K         11.9K     -4.0%
 Report: .agentdiff/experiments/exp_.../reports/index.html
```

Reports are self-contained HTML files (no server, no CDN), plus Markdown/JSON/CSV exports
and SVG badges generated from the actual numbers.

## Quickstart

Prerequisites: Python 3.11+, Git, and at least one coding-agent CLI installed and
authenticated (`doctor` checks this).

```bash
# from a local checkout (this repository)
uv sync
uv run agentdiff doctor
uv run agentdiff init
uv run agentdiff validate

# edit .agentdiff/benchmark.yaml: pick agents/models, describe tasks, add verification
uv run agentdiff run --json

# inspect results
uv run agentdiff results
uv run agentdiff show <experiment-id>
uv run agentdiff report <experiment-id> --format html
```

For a no-agent-needed tour of the engine, use the deterministic `fake` adapter
(explicitly selected with `agent: fake`; patch files are declared in config):

```bash
uv run agentdiff compare --agent fake --skill ./skills/review \
  --task "Fix add()" --verify "python -m pytest -q" --dry-run
```

## Supported agents

| Agent | Status | Headless mode | Tokens/cost |
|---|---|---|---|
| OpenCode (`opencode`) | verified against `opencode run --help` and live runs | `run --format json --auto --model` | parsed from `step_finish` (incl. reported cost) |
| Muse (`codex`) | verified against `codex exec --help` | `exec --json -m -C -s workspace-write` | parsed from `turn.completed` usage |
| Any CLI (`generic`) | bring-your-own | argv template in config (`{prompt}`, `{model}`, `{workspace}`) | best-effort JSON parsing |
| Claude Code (`claude-code`) | detection only | **unverified — use `generic` with your own command** | — |
| `fake` | test/demo only | deterministic scenarios | synthetic, config-declared |

Authentication always uses the agent CLI's own official mechanisms (subscriptions,
API keys in the environment). AgentDiff never extracts tokens and never proxies
subscription APIs. See [docs/adapters.md](docs/adapters.md).

## How it works

1. **Plan** — tasks × variants × repeats matrix from `benchmark.yaml` (strict Pydantic
   validation, `${ENV}` expansion with explicit errors, JSON Schema via `agentdiff schema`).
2. **Isolate** — each run materializes the base commit into a fresh workspace with a
   single-commit Git history (the original `.git` object database is never exposed, so
   gold patches cannot leak through history).
3. **Run** — the adapter executes the agent, streaming normalized events to `events.jsonl`;
   timeouts kill the process; secrets are redacted from every artifact.
4. **Evaluate** — the agent's diff is captured first; hidden evaluator files are overlaid
   only afterwards; your checks run in the workspace.
5. **Report** — SQLite + per-run artifacts (patch, logs, events, metrics), terminal table,
   HTML/Markdown/JSON reports, quality gates with CI exit codes.

Configuration, budgets (`max_usd`, `max_runs`, `max_tokens`, time limits), resume/rerun
from immutable manifests, and Git-history task discovery are documented in
[docs/configuration.md](docs/configuration.md) and [docs/methodology.md](docs/methodology.md).

## Security & privacy

Local-first, telemetry off, no data leaves your machine except through the coding agents
you run. Reports redact known secret shapes and exclude diffs/logs by default (opt-in
`--include-diffs`). The local sandbox is **not** a security boundary — treat agent-run
code as trusted-code execution; see [docs/security.md](docs/security.md) and
[SECURITY.md](SECURITY.md).

## Limitations (honest list)

- Docker sandbox *execution* is not wired into the orchestrator yet; selecting
  `execution.sandbox: docker` fails loudly instead of pretending. A hardened Docker
  command runner exists in `agentdiff.sandbox.docker` for trusted commands.
- Claude Code headless flags are unverified without a local binary; the adapter refuses
  to guess. Use `generic` with your verified `claude` command.
- Local mode has no network restriction. `restricted` networking is refused rather than
  faked, because the local sandbox cannot enforce it.
- A strict money cap cannot be guaranteed when a provider reports cost late or not at
  all; unknown cost is tracked as unknown and can reject the experiment if configured.
- One run proves little about a nondeterministic agent — AgentDiff says so in the report
  instead of crowning a winner on n=1.

## Roadmap

Docker execution mode · Claude Code adapter verification · structured JUnit parsing ·
public reproducible benchmark suites (AGENTS.md on/off, model cost/quality curves).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Tests are the contract: write the failing test
first, then the implementation; `uv run pytest -q` and `uv run ruff check src tests`.

## License

Apache-2.0 — see [LICENSE](LICENSE).

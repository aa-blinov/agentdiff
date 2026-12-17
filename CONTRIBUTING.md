# Contributing

## Development loop (TDD)

AgentDiff is developed test-first: failing test → implementation → green suite.

```bash
uv sync --extra dev
uv run pytest -q            # full suite (unit + integration + e2e; Docker suites skip without a daemon)
uv run ruff check src tests
```

- New behavior needs tests. Adapter CLI shapes must be verified against the real
  binary's `--help` (and ideally a live run) — never invent flags.
- If a capability is unavailable, declare it unavailable; do not simulate it.
- Secrets never go into code, fixtures, manifests, or reports. Tests use synthetic
  values only.
- Real-agent smoke tests are opt-in and never run in CI (they cost quota).

## Layout

`src/agentdiff/` mirrors the docs in `docs/`. Keep modules small and interfaces stable;
third-party adapters register via the `agentdiff.agents` entry point group.

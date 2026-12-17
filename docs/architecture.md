# Architecture

Modular monolith (TZ §9). One process, local files + SQLite, async scheduling over
synchronous agent subprocesses in worker threads.

```
CLI (Typer/Rich)
  -> Experiment Orchestrator (plan, budget, resume)
       -> Scheduler (asyncio semaphore + to_thread runs)
            -> Agent Adapter        (agents/)
            -> Sandbox Provider     (sandbox/: workspace materialization, docker runner)
            -> Evaluation Engine    (evaluation/)
            -> Event Collector      (events/: normalized JSONL)
            -> Metrics Collector    (metrics/: tokens, cost, stats)
  -> Result Repository (storage/: SQLite state.db + per-run artifacts)
  -> Report Generator (reporting/: HTML/Markdown/JSON/CSV, badges, gates)
```

Key invariants:

- A run's workspace is materialized from the base commit via `git archive` (or a plain
  copy for non-Git sources) and given a fresh single-commit history. The source `.git`
  object database is never copied, so future commits/gold patches are unreachable.
- Verification files (`eval_files`) are overlaid **after** the agent finishes and its
  diff is captured; agent edits to test files are rolled back first (the captured
  diff still records them). Check commands come from the user's config, never from
  agent output. `validate --controls` additionally proves a suite discriminates
  (F2P red at base, P2P green, reference green, faulty red) before it is trusted.
- Events are the single source of truth for tokens/cost; metrics are recomputed from
  persisted `events.jsonl`.
- Manifests are immutable and secret-redacted (values that came from the environment
  are stored back as `${VAR}` placeholders so resume/rerun can re-expand them).
- Run statuses distinguish *unsuccessful* (`failed`, `timeout` — the agent ran and lost)
  from *invalid* (`error`, `cancelled`, `skipped` — infrastructure/adapter failure).
  Invalid runs are excluded from success-rate denominators but always counted.

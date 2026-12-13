# AgentDiff

Benchmark your coding agents. Measure what actually works.

AgentDiff is a local, open-source harness for controlled comparisons of AI coding
agents. You change a model, install a Skill, add an MCP server or rewrite
`AGENTS.md`, and you want to know whether the change helped. AgentDiff runs the same
task on the same starting commit under two configurations, scores both with your own
checks, and reports the difference in success rate, tokens, wall time and cost.

Website: <https://aa-blinov.github.io/agentdiff/>
Release: [v1.0.0](https://github.com/aa-blinov/agentdiff/releases/tag/v1.0.0)

## The problem

Agent tooling changes faster than anyone can evaluate it. A new Skill may cost twice
the tokens and fix nothing. A cheaper model may pass your tests more often than an
expensive one. Without a repeatable comparison, these decisions are made from
impressions, and regressions are noticed weeks later.

AgentDiff treats a comparison as an experiment: fixed starting commit, fixed prompt,
fixed checks, multiple runs, and a report that states what the data does and does not
support.

## What it does

- Runs your installed coding agents, or any CLI through a command template.
- Materializes each run from the same commit into a fresh workspace, without the
  source `.git` history. Runs execute in hardened Docker containers by default:
  clean harness image, provisioned per-run profile, host credentials only through an
  explicit allowlist.
- Overlays per-variant skills and config files, then captures the result diff before
  hidden evaluation files are applied.
- Scores runs with your commands, file assertions and diff guards. No LLM judge.
- Records normalized events in JSONL, metrics in SQLite and artifacts per run: patch,
  logs, verification results, token and cost data.
- Reports successes, failures, timeouts and invalid runs separately, with paired
  comparisons and Wilson intervals.
- Enforces budgets, supports resume and rerun from an immutable manifest, and exits
  non-zero when a quality gate fails.

## Demo

A real result from this repository's skill test, produced by the command below
(`examples/skill-comparison-real`):

```
$ agentdiff run --config benchmark.yaml

Benchmark: humanizer-ru-skill-test
Tasks: 1   Variants: 2   Repeats: 2   Total runs: 4

Metric             Baseline    Candidate   Delta
Success rate          100.0%        50.0%   -50.0 pp
Median duration        127.0s       361.2s   +184.3%
Total tokens          466,994      533,436   +14.2%

Insufficient evidence to establish a reliable improvement. (paired tasks: 1)
Report: .agentdiff/experiments/exp_20261212_191757_b40247/reports/index.html
```

The candidate installed a real third-party skill and still lost to the baseline: it
was slower and one run timed out. AgentDiff reports this as it happened.

## Quickstart

Requirements: Python 3.11 or newer, Git, and at least one coding agent CLI installed
and authenticated. `agentdiff doctor` checks all of it.

```bash
git clone https://github.com/aa-blinov/agentdiff.git
cd agentdiff
uv sync

uv run agentdiff doctor
uv run agentdiff init
uv run agentdiff validate
uv run agentdiff run --json
uv run agentdiff show <experiment-id>
uv run agentdiff report <experiment-id> --format html
```

`init` writes `.agentdiff/benchmark.yaml`, `tasks/` and `variants/`. Edit the config,
then run. To compare two configurations without writing YAML:

```bash
# same agent, with and without a skill
uv run agentdiff compare --agent opencode --skill ./skills/review \
  --task "Fix the failing authentication test" --verify "pytest tests/auth -q"

# two agents, two models
uv run agentdiff compare --baseline opencode --candidate codex \
  --baseline-model MODEL_A --candidate-model MODEL_B \
  --task "Fix the failing authentication test" --verify "pytest tests/auth -q"

# print the generated config and exit
uv run agentdiff compare ... --dry-run
```

If no agent is available, the deterministic `fake` adapter exercises the whole engine:

```bash
uv run agentdiff run --config examples/quickstart/benchmark.yaml
```

Credentials are never written by AgentDiff. Provider keys belong in the environment
of the agent CLI, for example `OPENROUTER_API_KEY`; manifests store `${VAR}`
placeholders, not values.

## Supported agents

| Agent | Status | Headless invocation | Usage data |
|---|---|---|---|
| OpenCode | verified against the installed CLI and live runs | `opencode run --format json --auto --model <provider/model>` | tokens and reported cost parsed from `step_finish` |
| Codex CLI | flags verified against `codex exec --help` | `codex exec --json -m <model> -C <dir> -s workspace-write` | tokens parsed from `turn.completed` |
| Generic | any CLI, argv template with `{prompt}`, `{model}`, `{workspace}` | your command | best-effort JSON parsing |
| Claude Code | detection only | not verified, use the generic adapter | not available |
| fake | tests and demos | configuration only | synthetic, declared in config |

Claude Code is not wired into the headless runner because its flags were not verified
on a machine with the binary. The adapter refuses to guess instead of inventing them.

## Commands

| Command | Purpose |
|---|---|
| `agentdiff init` | create `.agentdiff/` with a starter benchmark |
| `agentdiff doctor` | check Git, Docker, agents, versions, configuration |
| `agentdiff validate` | strict configuration validation |
| `agentdiff schema` | print the JSON Schema for `benchmark.yaml` |
| `agentdiff run` | run an experiment from configuration |
| `agentdiff compare` | build and run an ad hoc two-variant comparison |
| `agentdiff results` | list experiments |
| `agentdiff show` | print one experiment summary |
| `agentdiff report` | write HTML, Markdown, JSON, CSV or a badge |
| `agentdiff badge` | render an SVG badge from recorded values |
| `agentdiff rerun` | new experiment from a saved manifest |
| `agentdiff resume` | continue an interrupted experiment |
| `agentdiff discover` | mine task candidates from Git history |
| `agentdiff clean` | delete old results, with confirmation |

`run`, `compare`, `rerun`, `resume` and `results` accept `--json` for machine-readable
output. `run --ci` writes a GitHub step summary and returns a non-zero exit code when a
gate fails. `--pricing-file` attaches a model price table for cost estimation.

## Configuration

```yaml
version: 1

benchmark:
  name: python-backend-benchmark

execution:
  sandbox: docker         # default; local is an explicit trusted-only opt-in
  provision_skills_to_profile: true
  repeats: 3
  parallelism: 2
  timeout_seconds: 600
  budget:
    max_usd: 20
    max_runs: 50
    unknown_cost_policy: reject

variants:
  baseline:
    agent: opencode
    model: ${MODEL_ID}
  candidate:
    agent: opencode
    model: ${MODEL_ID}
    skills: [./skills/optimized]
    config_files:
      AGENTS.md: ./configs/optimized/AGENTS.md

tasks:
  - id: fix-auth
    title: Fix authentication bug
    base_commit: HEAD
    prompt: |
      Fix the authentication bug. Preserve the public API.
    verification:
      - id: tests
        command: pytest tests/auth -q
        required: true
    eval_files:
      tests/test_hidden_auth.py: ./hidden/test_hidden_auth.py

evaluation:
  gates:
    - metric: success_rate
      relative_to: baseline
      min_delta_percentage_points: -5
    - metric: estimated_cost_usd
      relative_to: baseline
      max_ratio: 1.10

report:
  formats: [html, markdown, json]
```

Details: [docs/configuration.md](docs/configuration.md).

## How a run works

1. The plan enumerates tasks, variants and repeats, and checks budgets before
   anything starts.
2. The sandbox materializes the base commit into a new directory with a single-commit
   Git history. The original repository is untouched.
3. Variant skills and config files are copied into the workspace. The agent runs, and
   its events are normalized into `events.jsonl`.
4. The diff is captured. Only then are hidden evaluation files applied and the checks
   executed, so an agent cannot edit the tests that grade it.
5. Metrics are recomputed from persisted events, stored in SQLite, and rendered into
   reports.

## Evaluation methodology

- Success requires every required check to pass.
- Invalid runs (`error`, `cancelled`, `skipped`) are excluded from success-rate
  denominators and counted separately. Failed checks and timeouts are unsuccessful
  runs, not infrastructure errors.
- Variants are compared paired by task, with the delta expressed in percentage points.
  Below three paired tasks the report prints "Insufficient evidence to establish a
  reliable improvement" instead of a verdict.
- With one run per task the delta is tested with the exact two-sided McNemar test on
  discordant pairs. With repeats, task-level rates are compared and the interval is a
  percentile bootstrap resampled over tasks (2000 resamples, fixed seed). Repeats are
  never counted as independent pairs.
- Success rates carry a 95% Wilson interval. Durations report median and mean, with
  p95 once there are at least five observations. `holm_adjust` provides
  Holm-Bonferroni control when several tests are reported.
- Cost is `reported`, `estimated` from your price table, or `unavailable`. Unknown is
  never treated as zero, and coverage counts are shown.
- No composite score is produced by default.

References behind these choices: SWE-bench (arXiv:2310.06770), HumanEval
(arXiv:2107.03374), Wilson (JASA 1927, doi:10.1080/01621459.1927.10502953),
Dietterich (Neural Computation 1998, doi:10.1162/089976698300017197), Georges et al.
(SIGPLAN Notices 2007, doi:10.1145/1297105.1297033), McNemar (Psychometrika 1947,
doi:10.1007/BF02295996), Holm (Scandinavian Journal of Statistics 1979), Efron and
Tibshirani (An Introduction to the Bootstrap, 1993). Full text in
[docs/methodology.md](docs/methodology.md).

## Docker sandbox

Docker is the default. Build the clean harness image from the repository
(`docker/Dockerfile.opencode`, pinned OpenCode version, no host skills or logins):

```bash
docker build -f docker/Dockerfile.opencode -t agentdiff-opencode:local docker/
```

```yaml
execution:
  sandbox: docker
  provision_skills_to_profile: true
sandbox:
  image: agentdiff-opencode:local
  memory: 4g
  cpus: 2
  network:
    mode: restricted
variants:
  candidate:
    env:
      OPENROUTER_API_KEY: ${OPENROUTER_API_KEY}
    skills: [./skills/caveman]
    profile_files:
      ".local/share/opencode/auth.json": ~/.local/share/opencode/auth.json
```

Each run gets its own container: non-root, all capabilities dropped,
`no-new-privileges`, no Docker socket, PID/memory/CPU limits, only the workspace
mounted, and only variables listed in `variant.env`. The network policy is enforced:
`disabled` uses Docker's `none` network, `unrestricted` the bridge, `restricted` an
internal network with no outbound route. The image must contain the agent CLI.

On hosts where the Docker client loses container stdout (a WSL-hosted daemon on
Windows), set `AGENTDIFF_DOCKER_CLI="wsl -e docker"`; mount paths are translated to
`/mnt/<drive>/...` automatically.

## Reports and CI

`agentdiff report <id> --format html` writes a self-contained page: overview, task
matrix, run table and, on request, diffs. The page loads no external resources and
escapes agent-produced text. Markdown, JSON, CSV and SVG badges are generated from the
same data.

A generated report is committed as [docs/example-report.html](docs/example-report.html).
It is the HTML output of the skill experiment shown above, unedited.

`agentdiff run --ci` writes a GitHub step summary when `GITHUB_STEP_SUMMARY` is set,
and returns exit code 1 when a gate fails. A workflow example is in
[.github/workflows/benchmark.yml](.github/workflows/benchmark.yml).

## Security and privacy

- No telemetry, no backend, no account. Results stay in `.agentdiff/`.
- Known secret shapes and secret-looking keys are redacted from events, logs,
  manifests, errors and reports. Redaction is best effort, not a guarantee.
- The local sandbox is not a security boundary. Agent code runs with your user rights
  and environment, because it needs them to authenticate. Use it on repositories you
  trust.
- Agent CLIs that discover globally installed skills can leak them into a baseline in
  plain local mode. Set `execution.isolate_profile: true` for an empty per-run
  profile (credentials then come from `variant.env`), or use the Docker sandbox,
  which cannot see the host home at all. Experiment 1 in
  `examples/skill-comparison-real` documents the leak.
- Docker is the default sandbox. Local mode is an explicit opt-in for trusted
  repositories and records a warning event on every run.

Details: [docs/security.md](docs/security.md) and [SECURITY.md](SECURITY.md).

## Limitations

- Docker mode requires an image with the agent installed and does not isolate the
  provider's network traffic beyond the chosen policy; `restricted` blocks outbound
  access, including the model API.
- Local mode has no network isolation and is not a security boundary.
  `isolate_profile` hides the host home directory only; the agent still runs as a
  host process and inherits the rest of the environment. Prefer Docker.
- Claude Code headless support is unverified.
- A strict money cap cannot be guaranteed when the provider reports cost late or not
  at all.
- The statistics describe the tasks you wrote. One task with two repeats proves very
  little, and the report says so.
- MCP servers are configured through variant config files only; there is no dedicated
  MCP abstraction yet.

## Roadmap

Claude Code headless adapter, JUnit XML parsing, richer HTML dashboard, published
benchmark suites for AGENTS.md and model comparisons.

## Contributing

Tests come first: write the failing test, then the implementation. Before a pull
request run `uv run pytest -q` and `uv run ruff check src tests`. Adapter command
shapes must be verified against the real binary, and unavailable capability must be
declared, not simulated. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Apache-2.0. See [LICENSE](LICENSE).

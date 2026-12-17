# Configuration

`agentdiff init` creates `.agentdiff/benchmark.yaml`. The full schema is available via
`agentdiff schema` (JSON Schema generated from the Pydantic models). Validation is strict:
unknown fields, unsupported versions, duplicate task ids, and missing environment
variables are hard errors naming the offending field.

```yaml
version: 1
benchmark:
  name: python-backend-benchmark

execution:
  provision_skills_to_profile: false  # copy variant skills into the per-run profile
  scrub_test_edits: true   # restore agent-edited test files before scoring (diff still records them)
  repeats: 3
  parallelism: 2
  timeout_seconds: 600
  randomize_order: true
  budget:
    max_usd: 20           # known/reported spend tracked between runs
    max_runs: 50
    max_tokens: 1000000
    unknown_cost_policy: reject   # allow | reject

sandbox:
  image: agentdiff-opencode:local   # required; must contain the agent CLI and the verification toolchain

variants:
  baseline:
    agent: opencode
    model: ${MODEL_ID}    # expanded from the environment; missing var = explicit error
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
        role: fail_to_pass   # must fail at base_commit (see validate --controls)
    reference_patch: ./controls/reference.patch  # optional: correct solution for controls
    faulty_patch: ./controls/faulty.patch        # optional: broken variant, must fail the F2P check
    eval_files:           # overlaid AFTER the agent runs (hidden tests)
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

Verification check kinds: `command` (shell command, exit code), `file`
(exists/absent/contains/not_contains), `git_diff` (forbidden paths, test-deletion guard).

Pricing for cost estimation is supplied at runtime (`--pricing-file`, JSON or YAML:
`{"model-id": {"input_per_mtok": 2.0, "output_per_mtok": 4.0}}`). Reported cost from the
agent wins over estimates; unknown cost stays unknown (never zero).

## Docker sandbox

```yaml
sandbox:
  image: ghcr.io/you/agent-image:latest   # required; must contain the agent CLI
  memory: 4g
  cpus: 2
  network:
    mode: restricted                      # disabled | unrestricted | restricted
variants:
  baseline:
    agent: opencode
    model: openrouter/vendor/model:free
    env:
      OPENROUTER_API_KEY: ${OPENROUTER_API_KEY}
```

The agent command, setup commands and verification commands all run inside the same
throwaway container for a run. Every run gets: no privileged mode, no Docker socket,
all Linux capabilities dropped, `no-new-privileges`, a non-root user, PID/memory/CPU
limits, only the workspace mounted, and only the variables listed under
`variant.env`. The image has to provide the agent binary and its runtime; credentials
arrive through that explicit environment allowlist. A ready-made clean OpenCode image
is in `docker/Dockerfile.opencode` (pin the version: model catalogs differ between
harness versions).

With `provision_skills_to_profile: true`, each variant's skills are copied into its
per-run profile at `.agents/skills/<name>/`, and the provisioned profile entries are
bind-mounted into the container home (`sandbox.home`, default `/home/node`). The
comparison is then exactly "clean profile" vs "clean profile + this skill". Auth
files from the host can be forwarded the same way:

```yaml
variants:
  candidate:
    agent: opencode
    env:
      OPENROUTER_API_KEY: ${OPENROUTER_API_KEY}
    profile_files:
      ".local/share/opencode/auth.json": ~/.local/share/opencode/auth.json
```

Only the provisioned subtrees (`.agents`, `.config`, `.local`, ...) are mounted; the
rest of the image home, including the runtime model-catalog cache, stays in the
container layer. Raw YAML paths in `profile_files` are expanded relative to your
project root and must stay inside the profile.

`network.mode` is enforced, not declared: `disabled` uses Docker's `none` network,
`unrestricted` uses the default bridge, and `restricted` uses an internal Docker
network (`agentdiff-restricted`) that has no outbound route. An agent that calls a
provider API therefore needs `unrestricted` or a proxy inside the network.

On some Windows hosts the Docker client loses container stdout while the daemon runs
in WSL. Set `AGENTDIFF_DOCKER_CLI="wsl -e docker"` to use the WSL client; paths are
translated to `/mnt/<drive>/...` automatically.

## Profile isolation

Agents always run in Docker containers, so each run starts from the clean image
home: globally installed skills and configs on the host (for example
`~/.agents/skills`) are not visible to the agent and cannot contaminate the
baseline. Credentials stored in the real host profile (CLI logins) are invisible
too; pass provider keys explicitly via `variant.env`, or forward individual auth
files with `profile_files` (see above). There is no host/local execution mode.

## CLI quick comparisons

```bash
agentdiff compare --baseline opencode --candidate codex \
  --task "Fix it" --verify "pytest -q"
agentdiff compare --agent opencode --skill ./skills/review/SKILL.md \
  --task "Refactor" --verify "pytest -q"        # baseline vs baseline+skill
agentdiff compare --agent codex \
  --baseline-config ./configs/baseline --candidate-config ./configs/optimized \
  --task "Fix" --verify "pytest -q"             # config dirs become config_files
agentdiff compare ... --dry-run                 # print generated config
agentdiff validate --controls                   # F2P red at base / P2P green, reference+faulty controls
agentdiff autoeval --rounds 3 --repeats 3       # agent proposes criteria; stable ones are frozen and measured
```

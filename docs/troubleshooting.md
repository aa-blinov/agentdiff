# Troubleshooting

**`environment variable X is required but not set`**
Your config references `${X}`. Export it (`$env:X = "..."` in PowerShell) or remove the reference.

**Agent is suddenly unauthenticated with `isolate_profile: true`**
Expected: the empty per-run profile hides logins stored in your real profile
(`~/.config/opencode`, `~/.codex`, ...). Pass the provider key explicitly via
`variant.env`, for example `OPENROUTER_API_KEY: ${OPENROUTER_API_KEY}`.

**Run status `error` with "agent ... exited with code 1"**
Open the run's `agent.log` / `metadata.json` `error_message`. Common causes: provider
rate limit (429 — wait and `agentdiff resume <id>`), auth missing for the selected
provider (`opencode auth list` / `codex login`), or the CLI rejecting flags. For
Claude Code, see the `generic` adapter note in adapters.md.

**Run status `error` with "sandbox preparation failed"**
Setup commands (task or `sandbox.setup`) failed or timed out. This is an invalid run,
not an agent failure — fix the setup, then `agentdiff resume <id>`.

**Tokens/cost show `unknown`**
The adapter/provider did not report usage for that run, or no pricing was supplied for
estimation (`--pricing-file`). AgentDiff never fabricates zeros.

**`docker daemon is not available`**
Start Docker (or the WSL daemon: `wsl -u root systemctl start docker`) before running a
docker experiment, or switch to `execution.sandbox: local`.

**Docker runs succeed but `agent.log` is empty**
Some Windows Docker clients drop container stdout while the daemon runs in WSL. Set
`AGENTDIFF_DOCKER_CLI="wsl -e docker"`; paths are converted to `/mnt/<drive>/...`
automatically. `agentdiff doctor` and the integration tests detect this case.

**`sandbox.image: required when execution.sandbox is 'docker'`**
Provide an image that contains the agent CLI. `docker/Dockerfile.opencode` builds a
clean pinned OpenCode image: `docker build -t agentdiff-opencode:local docker/`.

**Docker run fails with `ProviderModelNotFoundError` for a model that exists on the host**
Model catalogs differ between harness versions, and deciding at runtime from a live
fetch is flaky. Pin the harness version in your image (the bundled
`docker/Dockerfile.opencode` pins OpenCode 2.5.1, whose catalog contains
`openrouter/meta/muse-ember-1.1:free`) and rebuild. The provider key must also be
present: without one, provider-scoped model lists come back empty.

**`unknown_cost_policy=reject` blocks my experiment**
The adapter does not report cost and no pricing exists for the model. Either supply
`--pricing-file` or set `unknown_cost_policy: allow` (spend is then tracked only where known).

**Windows: workspace files cannot be deleted**
Extracted Git objects can be read-only; AgentDiff retries deletion with chmod. If a
stray lock remains (antivirus), delete the run's `workspace` dir manually — diffs and
metrics are already persisted.

**Report shows "Insufficient evidence…"**
Fewer than 3 paired tasks. Add tasks/repeats before claiming an improvement.

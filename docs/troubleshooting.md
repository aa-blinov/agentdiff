# Troubleshooting

**`environment variable X is required but not set`**
Your config references `${X}`. Export it (`$env:X = "..."` in PowerShell) or remove the reference.

**Agent is suddenly unauthenticated inside the container**
Expected: containers start from a clean image home, so logins stored in your real
host profile (`~/.config/opencode`, `~/.codex`, ...) are not visible. Pass the
provider key explicitly via `variant.env`, for example
`OPENROUTER_API_KEY: ${OPENROUTER_API_KEY}`, or forward an auth file with
`variant.profile_files`.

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
Start Docker (or the WSL daemon: `wsl -u root systemctl start docker`) before running
an experiment. Agents run only in Docker containers, so there is no fallback mode.

**Docker runs succeed but `agent.log` is empty**
Some Windows Docker clients drop container stdout while the daemon runs in WSL. Set
`AGENTDIFF_DOCKER_CLI="wsl -e docker"`; paths are converted to `/mnt/<drive>/...`
automatically. `agentdiff doctor` and the integration tests detect this case.

**`sandbox.image: required (agents run only in Docker containers)`**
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
The `mde_pp` in the paired line tells you the smallest delta this design could
detect at 80% power; a wide interval means "collect more tasks", not "no effect".

**`validate --controls` reports a control problem**
The suite does not discriminate yet: a `fail_to_pass` check passes at
`base_commit`, a `pass_to_pass` check fails there, the `reference_patch` does
not pass, or the `faulty_patch` survives every F2P check. Outcomes must also
be consistent across control repeats (`--controls-repeats`, default 2); a
check that flips between repeats is flaky and is reported as such. Fix or
discard the task's checks; do not record the problem as a variant loss.

**`autoeval` aborts / no stable criteria survive**
The proposal agent produced no usable `criteria.json`, or every proposed
check was dropped (passes at base, fails on pilot, unstable, unsafe). Read the
per-criterion drop reasons, then retry with a better proposal
(`--propose-from baseline`) or supply your own `--criteria-file`.

**Container run fails with 401 `api_key_expired`**
The forwarded host auth file carries an expired key (host logins are not
refreshed inside the container). Issue a fresh key and pass it only via
`variant.env` placeholder (for example `OPENCODE_API_KEY: ${OPENCODE_API_KEY}`)
with the variable exported in your shell; never hardcode the value in YAML.

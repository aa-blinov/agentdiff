# Agent adapters

Universal interface (`agents/base.py`): `detect()`, `capabilities()`, `prepare()`,
`execute()` (event stream), `finalize()`, `cancel()`. Capabilities are declared, never
simulated; requesting an unsupported feature (model, reasoning, skills, MCP) fails
validation before any run starts.

## OpenCode (`agent: opencode`)

Verified against the installed `opencode` binary (`opencode run --help`) and live runs:

```
opencode run --format json --auto --model <provider/model[#variant]> <prompt>
```

Runs with cwd = run workspace, inside the Docker container. Events: `text` parts →
`agent_message`; `step_finish` tokens (`input/output/reasoning/cache.read/cache.write`)
→ `token_usage`; `cost` → reported cost. Auth: provider keys arrive only through
`variant.env` (for example `OPENCODE_API_KEY: ${OPENCODE_API_KEY}`) or auth files
forwarded with `variant.profile_files`; host logins are invisible in the container.
Skills/MCP: supplied through variant `config_files` (e.g. `opencode.json`, skill dirs)
and `skills`, provisioned into the per-run profile when
`execution.provision_skills_to_profile` is on.

## Codex (`agent: codex`)

Verified against `codex exec --help`:

```
codex exec --json -C <workspace> -s workspace-write -m <model> [-c model_reasoning_effort="..."] <prompt>
```

Usage parsed from `turn.completed`. Auth inside the container: `OPENAI_API_KEY` via
`variant.env`, or a Codex auth file forwarded with `variant.profile_files`.

## Claude Code (`agent: claude-code`)

Detection only in this build. Headless flags were **not** verified against an installed
`claude` binary, so the adapter refuses to invent them. Use `generic` with your own
verified command:

```yaml
variants:
  baseline:
    agent: generic
    extra:
      command: ["claude", "-p", "--output-format", "stream-json", "{prompt}"]
```

(adjust flags to your installed version — the template mechanism is the supported path).

## Generic (`agent: generic`)

argv template in `variant.extra.command` with `{prompt}`, `{model}`, `{workspace}`
placeholders. No shell is involved. Stdout lines are parsed as JSON when possible
(tolerant recursive token/text extraction), else as agent messages.

## Fake (`agent: fake`)

Deterministic test/demo adapter, only when explicitly configured. Scenarios:
`success`, `crash`, `partial`, `timeout`, `excessive`, `missing_tokens`, `cumulative`.
Applies `extra.patch_files` verbatim. Never used as a hidden stand-in for a real agent.

## Writing your own adapter (entry points)

```toml
[project.entry-points."agentdiff.agents"]
custom-agent = "custom_agent:CustomAgentAdapter"
```

Installed separately by the user; loaded lazily via `importlib.metadata`.

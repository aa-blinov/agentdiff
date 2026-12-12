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

Runs with cwd = run workspace. Events: `text` parts → `agent_message`; `step_finish`
tokens (`input/output/reasoning/cache.read/cache.write`) → `token_usage`; `cost` →
reported cost. Auth: `opencode auth` (subscription or provider API keys via env).
Skills/MCP: supplied through variant `config_files` (e.g. `opencode.json`, skill dirs)
and `skills`.

## Codex (`agent: codex`)

Verified against `codex exec --help`:

```
codex exec --json -C <workspace> -s workspace-write -m <model> [-c model_reasoning_effort="..."] <prompt>
```

Usage parsed from `turn.completed`. Auth: `codex login` or `OPENAI_API_KEY`.

## Claude Code (`agent: claude-code`)

Detection only in this build. Headless flags were **not** verified against a local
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

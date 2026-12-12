# Security model

See also [SECURITY.md](../SECURITY.md) for vulnerability reporting.

## Threat model (summary)

AgentDiff executes arbitrary agent-generated code by design. Protect against:

- **Secret leakage** — known secret shapes (`oc_sk_…`, `sk-…`, `AKIA…`, `ghp_…`,
  Bearer tokens, `key=value` pairs) and secret-looking keys are redacted in events,
  logs, manifests, error messages, and reports. Redaction is best-effort, **not** a
  guarantee: keep secrets out of prompts and repos you benchmark.
- **Test tampering** — diff captured before evaluator files are overlaid; hidden tests
  (`eval_files`) never enter the workspace while the agent runs; forbidden-path and
  test-deletion diff guards are available as checks. Passing tests evidence the
  configured criteria, not absolute correctness.
- **History leakage** — workspaces are materialized without the source `.git` object
  database (fresh single-commit history), so gold patches/future commits are not
  recoverable from Git history. A public model's memorized knowledge cannot be excluded.
- **Path traversal** — config/skill overlays and patch files are validated to stay
  inside the workspace (symlink-resolved).
- **Command injection** — agent CLIs are executed as argv lists (no shell). Verification
  and setup commands are the *user's own config* and run inside the run workspace by
  design; treat config files as trusted code.
- **Cost runaway** — budgets (runs/tokens/USD/time) are checked before planning and
  between runs; unknown cost is never treated as zero and can reject an experiment.
- **XSS in reports** — all user/agent-derived strings are HTML-escaped; reports load no
  external resources.

## Sandbox honesty

- **Local sandbox is not a security boundary.** The agent process runs with your user
  rights and environment (it needs them for its own auth). Use it only for repositories
  and tasks you trust.
- **Docker**: `agentdiff.sandbox.docker.run_command_in_docker` runs trusted commands in
  a throwaway container (non-root, `--cap-drop=ALL`, `no-new-privileges`, network
  none/bridge, no Docker socket). Full Docker *agent execution* is not yet wired into
  the orchestrator; selecting it fails loudly. Docker is defense-in-depth, not proof
  against malicious code.
- **Network**: local mode cannot restrict networking. `restricted` is refused in the
  Docker runner rather than faked.

## Privacy defaults

Telemetry: none. Public reports exclude diffs, raw logs, prompts, and secrets by
default (`--include-diffs` opts in for local HTML reports). `.agentdiff/` state is
yours; the `init` template git-ignores experiments and the state DB.

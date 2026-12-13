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
  and tasks you trust. `execution.isolate_profile: true` additionally hides the host
  home directory (global skills, stored logins) behind an empty per-run profile, but
  the process, network and remaining environment stay yours.
- **Docker (`execution.sandbox: docker`, the default)**: the agent, setup commands and
  checks run in a throwaway container per run: non-root user, all capabilities dropped,
  `no-new-privileges`, no privileged mode, no Docker socket, PID/memory/CPU limits, only
  the run workspace and the provisioned profile entries mounted, and only `variant.env`
  variables passed through. The image must provide the agent CLI with a clean install
  (see `docker/Dockerfile.opencode`); credentials come from the host only through the
  explicit allowlist or `profile_files` auth forwarding. Docker is defense-in-depth,
  not proof against malicious code. Local mode exists only as an explicit opt-in for
  trusted repositories and writes a warning event into every run.
- **Network**: local mode has no network isolation. In Docker mode the policy is
  enforced: `disabled` = Docker `none`, `unrestricted` = bridge, `restricted` = an
  internal Docker network with no outbound route. Agents that call provider APIs need
  `unrestricted` or an in-network proxy.

## Privacy defaults

Telemetry: none. Public reports exclude diffs, raw logs, prompts, and secrets by
default (`--include-diffs` opts in for local HTML reports). `.agentdiff/` state is
yours; the `init` template git-ignores experiments and the state DB.

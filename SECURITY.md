# Security Policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately through GitHub Security Advisories
(Repository → Security → Advisories → "Report a vulnerability") rather than opening a
public issue. Do not include real credentials or private code in reports; synthetic
proof-of-concepts are enough.

## Scope notes

AgentDiff runs coding agents and user-configured verification commands by design.
Issues in that intended execution (e.g. "the agent I ran executed code") are not
vulnerabilities unless AgentDiff escapes its documented boundaries:

- writer-side secret leakage into persisted artifacts/reports beyond best-effort redaction,
- gold-patch/history leakage into agent workspaces,
- path traversal outside workspaces via config/skill/eval overlays,
- evaluator tampering that inflates scores undetectably,
- XSS in generated reports.

See [docs/security.md](docs/security.md) for the full threat model.

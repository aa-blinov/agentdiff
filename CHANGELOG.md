# Changelog

## 0.1.1 — 2026-12-13

- Fix `load_config` treating raw YAML text as a filesystem path, which raised
  `OSError: File name too long` on Linux (found by CI; CLI paths were unaffected).

## 0.1.0 — 2026-12-13

First working release:

- CLI: `init`, `doctor`, `validate`, `schema`, `run`, `compare`, `results`, `show`,
  `report`, `badge`, `rerun`, `resume`, `discover`, `clean`.
- Strict YAML config (Pydantic, env expansion, JSON Schema), task×variant×repeat planning.
- Local sandbox with fresh-history workspaces; normalized JSONL events; SQLite storage;
  immutable redacted manifests; budget tracking; resume/rerun.
- Adapters: OpenCode and Codex (verified CLI shapes), generic argv templates,
  deterministic `fake` for tests, Claude Code detection (headless unverified → generic).
- Objective evaluation (command/file/git-diff checks, hidden eval-file overlay),
  quality gates with CI exit codes.
- Reports: self-contained HTML, Markdown, JSON, CSV, SVG badges.
- Git-history benchmark discovery with fail-to-pass validation.

Known limitations are listed in README.md "Limitations".

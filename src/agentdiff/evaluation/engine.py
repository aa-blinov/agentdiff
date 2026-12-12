from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from agentdiff.domain.models import Check, CheckResult
from agentdiff.sandbox.local import changed_files

_TAIL = 4000


def _tail(text: str) -> str:
    return text[-_TAIL:] if len(text) > _TAIL else text


def _run_command_check(ws: Path, check, env: dict | None) -> CheckResult:
    started = time.time()
    merged_env = {**os.environ, **(env or {})}
    try:
        proc = subprocess.run(
            check.command,
            shell=True,
            cwd=str(ws),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=check.timeout_seconds or 600,
            env=merged_env,
        )
        return CheckResult(
            id=check.id,
            kind="command",
            passed=proc.returncode == 0,
            required=check.required,
            exit_code=proc.returncode,
            output_tail=_tail((proc.stdout or "") + (proc.stderr or "")),
            duration_seconds=round(time.time() - started, 3),
        )
    except subprocess.TimeoutExpired as exc:
        out = ""
        if exc.stdout:
            out += (
                exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else exc.stdout
            )
        if exc.stderr:
            out += (
                exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr
            )
        return CheckResult(
            id=check.id,
            kind="command",
            passed=False,
            required=check.required,
            exit_code=None,
            output_tail=_tail(f"timeout after {check.timeout_seconds or 600}s\n{out}"),
            duration_seconds=round(time.time() - started, 3),
        )


def _run_file_check(ws: Path, check) -> CheckResult:
    started = time.time()
    target = ws / check.path
    passed = False
    detail = ""
    if check.mode == "exists":
        passed = target.exists()
        detail = f"{check.path} exists={passed}"
    elif check.mode == "absent":
        passed = not target.exists()
        detail = f"{check.path} absent={passed}"
    elif check.mode in ("contains", "not_contains"):
        if not target.is_file():
            detail = f"{check.path} is not a file"
        else:
            content = target.read_text(encoding="utf-8", errors="replace")
            needle = check.contains or ""
            passed = (needle in content) if check.mode == "contains" else (needle not in content)
            detail = f"{check.path} {check.mode} {needle!r}: {passed}"
    else:
        detail = f"unknown file check mode {check.mode!r}"
    return CheckResult(
        id=check.id,
        kind="file",
        passed=passed,
        required=check.required,
        output_tail=detail,
        duration_seconds=round(time.time() - started, 3),
    )


def _run_git_diff_check(ws: Path, check) -> CheckResult:
    started = time.time()
    files = changed_files(ws)
    problems: list[str] = []
    for f in files:
        for prefix in check.forbidden_paths:
            if f == prefix.rstrip("/") or f.startswith(prefix):
                problems.append(f"forbidden path changed: {f}")
    if check.forbid_test_deletion:
        status = subprocess.run(
            ["git", "-C", str(ws), "status", "--porcelain"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        ).stdout
        for line in status.splitlines():
            if line.startswith((" D", "D ")):
                path = line[3:].strip()
                if "test" in path.lower():
                    problems.append(f"test file deleted: {path}")
    return CheckResult(
        id=check.id,
        kind="git_diff",
        passed=not problems,
        required=check.required,
        output_tail="; ".join(problems) if problems else "no forbidden changes",
        duration_seconds=round(time.time() - started, 3),
    )


def evaluate_workspace(
    workspace: Path, checks: list[Check], env: dict | None = None
) -> list[CheckResult]:
    """Run objective checks. Commands come from the user's own config (trusted input,
    executed inside the run workspace); agent output is never trusted as a check result."""
    ws = Path(workspace)
    results: list[CheckResult] = []
    for check in checks:
        kind = getattr(check, "kind", None)
        if kind == "command":
            results.append(_run_command_check(ws, check, env))
        elif kind == "file":
            results.append(_run_file_check(ws, check))
        elif kind == "git_diff":
            results.append(_run_git_diff_check(ws, check))
        else:
            results.append(
                CheckResult(
                    id=check.id,
                    kind=str(kind),
                    passed=False,
                    required=check.required,
                    output_tail=f"unsupported check kind {kind!r}",
                )
            )
    return results


def checks_passed(results: list[CheckResult]) -> bool:
    """Success requires every required check to pass (TZ §14)."""
    return all(r.passed for r in results if r.required)

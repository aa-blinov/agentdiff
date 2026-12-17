from __future__ import annotations

import re
import subprocess
from pathlib import Path

import yaml

LOCK_FILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Cargo.lock",
    "go.sum",
    "Pipfile.lock",
    "composer.lock",
    "Gemfile.lock",
}

_FIX_RE = re.compile(r"\b(fix|fixes|fixed|bug|resolve|correct|repair|hotfix)\b", re.IGNORECASE)
_FEAT_RE = re.compile(r"\b(feat|implement|add|introduce)\b", re.IGNORECASE)
_SKIP_RE = re.compile(
    r"\b(format|formatting|lint|typo|docs|documentation|readme|version bump|release|chore)\b",
    re.IGNORECASE,
)
_TEST_FILE_RE = re.compile(
    r"(^|/)(test_[^/]*\.py|[^/]*_test\.py|tests?/|conftest\.py|[^/]*\.test\.(ts|tsx|js|jsx)|[^/]*\.spec\.(ts|tsx|js|jsx))",
    re.IGNORECASE,
)

MAX_CHANGED_LINES = 800
MAX_CHANGED_FILES = 25


def parse_since(value: str) -> int:
    m = re.fullmatch(r"(\d+)\s*([dwmy])?", str(value).strip().lower())
    if not m:
        raise ValueError(f"invalid --since value {value!r}; expected e.g. 90d, 2w, 30")
    n = int(m.group(1))
    unit = m.group(2) or "d"
    factor = {"d": 1, "w": 7, "m": 30, "y": 365}[unit]
    days = n * factor
    if days <= 0:
        raise ValueError(f"--since must be positive, got {value!r}")
    return days


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
    )


def _commit_files(repo: Path, sha: str) -> list[str]:
    out = _git(repo, "show", "--name-only", "--pretty=format:", sha, check=False).stdout
    return [l.strip() for l in out.splitlines() if l.strip()]


def _changed_lines(repo: Path, sha: str) -> int:
    out = _git(repo, "show", "--numstat", "--pretty=format:", sha, check=False).stdout
    total = 0
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].isdigit():
            total += int(parts[0]) + (int(parts[1]) if parts[1].isdigit() else 0)
    return total


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60].strip("-") or "task"


def _suggest_verification(test_files: list[str]) -> str:
    py_tests = [f for f in test_files if f.endswith(".py")]
    if py_tests:
        return "pytest " + " ".join(py_tests) + " -q"
    return ""


def discover_candidates(repo: Path, since: str = "90d", limit: int = 20) -> list[dict]:
    repo = Path(repo)
    days = parse_since(since)
    since_date = f"{days} days ago"
    out = _git(
        repo,
        "log",
        f"--since={since_date}",
        "--date=unix",
        "--format=%H%x1f%P%x1f%s%x1f%ct%x1e",
    ).stdout
    candidates: list[dict] = []
    for record in out.split("\x1e"):
        record = record.strip("\n")
        if not record.strip():
            continue
        parts = record.split("\x1f")
        if len(parts) < 4:
            continue
        sha, parents, subject, ts = (
            parts[0].strip(),
            parts[1].strip(),
            parts[2].strip(),
            parts[3].strip(),
        )
        parent_list = parents.split() if parents else []
        if len(parent_list) != 1:
            continue  # merges and roots are not single-parent fix candidates
        parent = parent_list[0]
        files = _commit_files(repo, sha)
        if not files:
            continue
        if all(Path(f).name in LOCK_FILES for f in files):
            continue
        if all(f.endswith((".md", ".rst", ".txt")) for f in files):
            continue
        if _SKIP_RE.search(subject) and "fix" not in subject.lower():
            continue
        lines = _changed_lines(repo, sha)
        if len(files) > MAX_CHANGED_FILES or lines > MAX_CHANGED_LINES:
            continue
        test_files = [f for f in files if _TEST_FILE_RE.search(f)]
        is_fix = bool(_FIX_RE.search(subject))
        is_feat = bool(_FEAT_RE.search(subject))
        if not (is_fix or is_feat or test_files):
            continue
        score = 0
        score += 3 if is_fix else 0
        score += 1 if is_feat else 0
        score += 2 if test_files else 0
        score += 1 if lines <= 200 else 0
        score += 1 if len(subject) >= 12 else 0
        body = _git(repo, "show", "-s", "--format=%b", sha, check=False).stdout.strip()
        prompt_lines = [
            f"Implement the change described by this historical issue: {subject}",
        ]
        if body:
            prompt_lines.append("")
            prompt_lines.append("Issue details:")
            prompt_lines.append(body[:2000])
        prompt_lines += [
            "",
            "Make the smallest change that satisfies the existing and new tests.",
            "Preserve the public API unless the issue says otherwise.",
        ]
        if test_files:
            prompt_lines.append(f"Relevant test files: {', '.join(test_files)}")
        candidates.append(
            {
                "id": f"{_slug(subject)}-{sha[:7]}",
                "title": subject,
                "commit": sha,
                "base_commit": parent,
                "parent": parent,
                "timestamp": int(ts) if ts.isdigit() else 0,
                "changed_files": files,
                "test_files": test_files,
                "has_tests": bool(test_files),
                "changed_lines": lines,
                "score": score,
                "verification_command": _suggest_verification(test_files),
                "prompt": "\n".join(prompt_lines),
                "status": "unverified",
                "tags": ["discovered"],
            }
        )
    candidates.sort(key=lambda c: (-c["score"], -c["timestamp"]))
    return candidates[: max(0, limit)]


def validate_candidate(
    repo: Path,
    candidate: dict,
    command: str,
    work_root: Path,
    timeout_seconds: int = 180,
) -> dict:
    """Fail-to-pass validation (TZ §15): the check must fail at base_commit and
    pass at the fix commit. Runs in throwaway materialized copies."""
    from agentdiff.sandbox.workspace import prepare_workspace, remove_tree

    repo = Path(repo)
    work_root = Path(work_root)
    work_root.mkdir(parents=True, exist_ok=True)
    results: dict = {"commit": candidate.get("commit"), "base_commit": candidate.get("base_commit")}

    def run_at(ref: str, label: str) -> bool:
        ws = work_root / label
        prepare_workspace(repo, ws, base_commit=ref)
        try:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=str(ws),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
            )
            return proc.returncode == 0
        except subprocess.TimeoutExpired:
            return False
        finally:
            remove_tree(ws)

    try:
        results["fail_before"] = not run_at(candidate["base_commit"], "before")
    except Exception as exc:
        results.update(status="unverified", detail=f"base run failed to prepare: {exc}")
        return results
    try:
        results["pass_after"] = run_at(candidate["commit"], "after")
    except Exception as exc:
        results.update(status="unverified", detail=f"fix run failed to prepare: {exc}")
        return results
    results["status"] = (
        "verified" if results.get("fail_before") and results.get("pass_after") else "invalid"
    )
    return results


def materialize_task(candidate: dict, dest: Path) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    task = {
        "id": candidate["id"],
        "title": candidate["title"],
        "base_commit": candidate["base_commit"],
        "prompt": candidate["prompt"],
        "verification": [
            {
                "id": "tests",
                "command": candidate.get("verification_command") or "pytest -q",
                "required": True,
            }
        ],
        "tags": candidate.get("tags", ["discovered"]),
        "discovered_from": {
            "commit": candidate["commit"],
            "parent": candidate["base_commit"],
            "score": candidate.get("score"),
            "has_tests": candidate.get("has_tests"),
            "status": candidate.get("status", "unverified"),
            "test_files": candidate.get("test_files", []),
        },
    }
    dest.write_text(yaml.safe_dump(task, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return dest

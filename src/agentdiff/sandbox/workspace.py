from __future__ import annotations

import io
import os
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path


def remove_tree(path: Path) -> None:
    """Delete a tree even when extracted files are read-only (Windows git objects).

    Implemented by hand because `shutil.rmtree`'s error handler differs across
    versions: `onexc` needs 3.12+, and on 3.11 `ignore_errors=True` suppresses
    the `onerror` callback that made read-only files removable.
    """
    p = Path(path)
    if not p.exists():
        return

    def _chmod(target: Path) -> None:
        try:
            os.chmod(target, stat.S_IRWXU)
        except OSError:
            pass

    for root, dirs, files in os.walk(p, topdown=False):
        for name in files:
            fp = Path(root) / name
            _chmod(fp)
            try:
                fp.unlink()
            except OSError:
                pass
        for name in dirs:
            dp = Path(root) / name
            _chmod(dp)
            try:
                if dp.is_symlink():
                    dp.unlink()
                else:
                    dp.rmdir()
            except OSError:
                pass
    _chmod(p)
    try:
        p.rmdir()
    except OSError:
        pass
    if p.exists():
        shutil.rmtree(p, ignore_errors=True)


_IGNORE = {
    ".git",
    ".agentdiff",
    "__pycache__",
    ".venv",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
}


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
    )


def _is_git_repo(source: Path) -> bool:
    return (source / ".git").exists()


def _materialize_from_archive(source: Path, base_commit: str, dest: Path) -> str:
    sha = subprocess.run(
        ["git", "-C", str(source), "rev-parse", f"{base_commit}^{{commit}}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout.strip()
    archive = subprocess.run(
        ["git", "-C", str(source), "archive", sha],
        capture_output=True,
        check=True,
    )
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout), mode="r:") as tf:
        tf.extractall(dest, filter="data")
    return sha


def _materialize_by_copy(source: Path, dest: Path) -> None:
    shutil.copytree(
        source,
        dest,
        ignore=shutil.ignore_patterns(*_IGNORE),
    )


def _init_fresh_history(dest: Path) -> str:
    _git(dest, "init", "-q")
    _git(dest, "config", "user.email", "agentdiff@localhost")
    _git(dest, "config", "user.name", "AgentDiff")
    _git(dest, "add", "-A")
    _git(dest, "commit", "-qm", "agentdiff base", "--allow-empty")
    return _git(dest, "rev-parse", "HEAD").stdout.strip()


def prepare_workspace(source: Path, dest: Path, base_commit: str = "HEAD") -> dict:
    """Create an independent workspace copy with a fresh single-commit history.

    The original .git object database is never exposed to the agent, so future
    commits / gold patches cannot be recovered from history (TZ §15).
    """
    source = Path(source)
    dest = Path(dest)
    if dest.exists():
        remove_tree(dest)
    base_sha = ""
    used_archive = False
    if _is_git_repo(source):
        try:
            base_sha = _materialize_from_archive(source, base_commit, dest)
            used_archive = True
        except Exception:
            if dest.exists():
                remove_tree(dest)
    if not used_archive:
        _materialize_by_copy(source, dest)
    fresh_sha = _init_fresh_history(dest)
    return {
        "workspace": str(dest),
        "base_commit": base_sha or fresh_sha,
        "fresh_history_commit": fresh_sha,
        "source": str(source),
        "materialization": "git_archive" if used_archive else "copy",
    }


def capture_diff(workspace: Path) -> str:
    ws = Path(workspace)
    _git(ws, "add", "-A", check=False)
    proc = _git(ws, "diff", "--cached", "--binary", check=False)
    return proc.stdout


def is_test_path(path: str) -> bool:
    """True for paths that look like tests (used to scrub agent test edits)."""
    parts = [p.lower() for p in Path(path).parts]
    if any(part in ("test", "tests", "__tests__") for part in parts):
        return True
    name = parts[-1] if parts else ""
    return (
        name == "conftest.py"
        or name.startswith("test_")
        or "_test." in name
        or ".test." in name
        or name.endswith("_test.py")
    )


def restore_test_files(workspace: Path, paths: list[str]) -> list[str]:
    """Undo agent edits to test files in the workspace (after diff capture).

    Files that existed at HEAD are restored from HEAD; agent-added test files
    are deleted. Returns the paths actually scrubbed. The captured patch is
    unaffected (it is already text in memory), so tampering stays visible in
    the diff while evaluation runs against pristine tests.
    """
    ws = Path(workspace)
    scrubbed: list[str] = []
    for rel in paths:
        target = ws / rel
        exists_at_head = _git(ws, "cat-file", "-e", f"HEAD:{rel}", check=False).returncode == 0
        if exists_at_head:
            _git(ws, "checkout", "HEAD", "--", rel, check=False)
            scrubbed.append(rel)
        elif target.is_file():
            target.unlink()
            scrubbed.append(rel)
    if scrubbed:
        _git(ws, "reset", "-q", check=False)
    return scrubbed


def changed_files(workspace: Path) -> list[str]:
    ws = Path(workspace)
    proc = _git(ws, "status", "--porcelain", check=False)
    files = []
    for line in proc.stdout.splitlines():
        if len(line) > 3:
            files.append(line[3:].strip().strip('"'))
    return files


def _assert_inside(base: Path, target: Path) -> Path:
    resolved = (base / target).resolve() if not target.is_absolute() else target.resolve()
    base_r = base.resolve()
    if resolved != base_r and base_r not in resolved.parents:
        raise ValueError(f"path {target} is outside workspace {base} (escapes workspace)")
    return resolved


def overlay_files(workspace: Path, mapping: dict[str, str]) -> None:
    ws = Path(workspace)
    for dest_rel, src in mapping.items():
        dest = _assert_inside(ws, Path(dest_rel))
        source = Path(src)
        if not source.exists():
            raise FileNotFoundError(f"overlay source not found: {source}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(source, dest)
        else:
            shutil.copy2(source, dest)

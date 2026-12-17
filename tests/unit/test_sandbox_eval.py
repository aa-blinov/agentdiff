import subprocess
import sys

import pytest

from agentdiff.domain.models import CommandCheck, FileCheck, GitDiffCheck
from agentdiff.evaluation.engine import evaluate_workspace
from agentdiff.sandbox.workspace import (
    capture_diff,
    overlay_files,
    prepare_workspace,
)


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    src = tmp_path / "repo"
    src.mkdir()
    (src / "app.py").write_text("def add(a, b):\n    return a - b\n")
    git(src, "init", "-q")
    git(src, "config", "user.email", "t@t.t")
    git(src, "config", "user.name", "T")
    git(src, "add", "-A")
    git(src, "commit", "-qm", "initial buggy")
    return src


def test_prepare_workspace_is_independent_copy_with_fresh_history(repo, tmp_path):
    ws = tmp_path / "ws1"
    info = prepare_workspace(repo, ws)
    assert (ws / "app.py").exists()
    assert info["base_commit"]
    # fresh single-commit history: future/original history not visible
    out = subprocess.run(
        ["git", "-C", str(ws), "log", "--oneline"], capture_output=True, text=True, check=True
    )
    assert len(out.stdout.strip().splitlines()) == 1
    # independence: editing the copy does not touch the source
    (ws / "app.py").write_text("changed")
    assert "a - b" in (repo / "app.py").read_text()


def test_prepare_workspace_at_older_commit(repo, tmp_path):
    (repo / "app.py").write_text("def add(a, b):\n    return a + b\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "fix")
    ws = tmp_path / "ws_old"
    prepare_workspace(repo, ws, base_commit="HEAD~1")
    assert "a - b" in (ws / "app.py").read_text()


def test_capture_diff_contains_agent_change(repo, tmp_path):
    ws = tmp_path / "ws2"
    prepare_workspace(repo, ws)
    (ws / "app.py").write_text("def add(a, b):\n    return a + b\n")
    patch = capture_diff(ws)
    assert "a + b" in patch
    assert "app.py" in patch


def test_overlay_files_and_path_traversal_guard(repo, tmp_path):
    ws = tmp_path / "ws3"
    prepare_workspace(repo, ws)
    extra = tmp_path / "AGENTS.md"
    extra.write_text("be careful")
    overlay_files(ws, {"AGENTS.md": str(extra)})
    assert (ws / "AGENTS.md").read_text() == "be careful"
    with pytest.raises(ValueError, match="outside"):
        overlay_files(ws, {"../evil.txt": str(extra)})


def test_evaluate_command_file_and_diff_checks(repo, tmp_path, host_runner):
    ws = tmp_path / "ws4"
    prepare_workspace(repo, ws)
    (ws / "app.py").write_text("def add(a, b):\n    return a + b\n")
    (ws / "notes.txt").write_text("hello world")
    checks = [
        CommandCheck(id="unit", command=f'{sys.executable} -c "assert 1+1==2"'),
        FileCheck(id="notes", path="notes.txt", mode="contains", contains="world"),
        GitDiffCheck(id="no-evil", forbidden_paths=["secrets/"]),
    ]
    results = evaluate_workspace(ws, checks, runner=host_runner)
    by_id = {r.id: r for r in results}
    assert by_id["unit"].passed
    assert by_id["notes"].passed
    assert by_id["no-evil"].passed


def test_evaluate_detects_forbidden_path_and_failing_command(repo, tmp_path, host_runner):
    ws = tmp_path / "ws5"
    prepare_workspace(repo, ws)
    (ws / "secrets").mkdir()
    (ws / "secrets" / "x.txt").write_text("leak")
    checks = [
        CommandCheck(id="fail", command=f'{sys.executable} -c "raise SystemExit(3)"'),
        GitDiffCheck(id="guard", forbidden_paths=["secrets/"]),
    ]
    results = evaluate_workspace(ws, checks, runner=host_runner)
    by_id = {r.id: r for r in results}
    assert not by_id["fail"].passed
    assert by_id["fail"].exit_code == 3
    assert not by_id["guard"].passed


def test_evaluate_command_timeout(repo, tmp_path, host_runner):
    ws = tmp_path / "ws6"
    prepare_workspace(repo, ws)
    checks = [
        CommandCheck(
            id="slow",
            command=f'{sys.executable} -c "import time; time.sleep(10)"',
            timeout_seconds=1,
        )
    ]
    results = evaluate_workspace(ws, checks, runner=host_runner)
    assert not results[0].passed
    assert "timeout" in results[0].output_tail.lower()


def test_evaluate_command_check_requires_docker_runner(repo, tmp_path):
    ws = tmp_path / "ws7"
    prepare_workspace(repo, ws)
    checks = [CommandCheck(id="unit", command=f'{sys.executable} -c "assert 1+1==2"')]
    with pytest.raises(RuntimeError, match="docker runner"):
        evaluate_workspace(ws, checks)

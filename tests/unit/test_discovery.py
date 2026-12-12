import subprocess
import sys

import pytest
import yaml

from agentdiff.discovery.git_tasks import (
    discover_candidates,
    materialize_task,
    parse_since,
    validate_candidate,
)


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


def commit_all(cwd, message):
    git(cwd, "add", "-A")
    git(cwd, "commit", "-qm", message)
    return subprocess.run(
        ["git", "-C", str(cwd), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture
def history(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("def add(a, b):\n    return a - b\n")
    (repo / "test_app.py").write_text(
        "from app import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"
    )
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@t.t")
    git(repo, "config", "user.name", "T")
    c1 = commit_all(repo, "initial implementation")

    # lockfile-only chore (must be excluded)
    (repo / "poetry.lock").write_text("lock-v1\n")
    commit_all(repo, "chore: update lockfile")

    # the real fix (must be discovered)
    (repo / "app.py").write_text("def add(a, b):\n    return a + b\n")
    (repo / "test_app.py").write_text(
        "from app import add\n\ndef test_add():\n    assert add(2, 3) == 5\n    assert add(-1, 1) == 0\n"
    )
    c_fix = commit_all(repo, "fix: correct add implementation")

    # docs only (must be excluded)
    (repo / "README.md").write_text("# docs\n")
    commit_all(repo, "docs: update readme")

    # formatting churn across many files (must be excluded)
    for i in range(30):
        (repo / f"mod_{i}.py").write_text(f"# module {i}\n")
    commit_all(repo, "format code with formatter")

    # merge commit (must be excluded)
    git(repo, "checkout", "-qb", "feature")
    (repo / "feat.py").write_text("x = 1\n")
    commit_all(repo, "feat: add feature module")
    git(repo, "checkout", "-q", "-")
    branch = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    git(repo, "merge", "-q", "--no-ff", "-m", "merge feature branch", "feature")

    return {"repo": repo, "initial": c1, "fix": c_fix, "branch_point": branch}


def test_parse_since():
    assert parse_since("90d") == 90
    assert parse_since("2w") == 14
    assert parse_since("30") == 30
    assert parse_since("1y") == 365
    with pytest.raises(ValueError):
        parse_since("soon")
    with pytest.raises(ValueError):
        parse_since("-5d")


def test_discover_finds_fix_and_excludes_noise(history):
    repo = history["repo"]
    candidates = discover_candidates(repo, since="365d", limit=20)
    commits = [c["commit"] for c in candidates]
    assert history["fix"] in commits
    fix = next(c for c in candidates if c["commit"] == history["fix"])
    assert fix["base_commit"] != fix["commit"]
    assert fix["has_tests"] is True
    assert "test_app.py" in fix["test_files"]
    assert "pytest" in fix["verification_command"]
    # no gold patch leakage in the prompt given to an agent
    assert "a + b" not in fix["prompt"]
    assert "return a" not in fix["prompt"]
    subjects = " ".join(c["title"] for c in candidates).lower()
    assert "lockfile" not in subjects
    assert "format code" not in subjects
    assert "merge" not in subjects
    assert "docs:" not in subjects


def test_discover_limit(history):
    candidates = discover_candidates(history["repo"], since="365d", limit=1)
    assert len(candidates) <= 1


def test_discover_since_filters_old(history):
    candidates = discover_candidates(history["repo"], since="365d", limit=0)
    assert candidates == []


def test_validate_candidate_fail_to_pass(history, tmp_path):
    repo = history["repo"]
    fix = next(
        c
        for c in discover_candidates(repo, since="365d", limit=20)
        if c["commit"] == history["fix"]
    )
    cmd = f"{sys.executable} -m pytest test_app.py -q"
    result = validate_candidate(repo, fix, cmd, work_root=tmp_path / "val")
    assert result["fail_before"] is True
    assert result["pass_after"] is True
    assert result["status"] == "verified"


def test_validate_candidate_invalid_when_always_passing(history, tmp_path):
    repo = history["repo"]
    fix = next(
        c
        for c in discover_candidates(repo, since="365d", limit=20)
        if c["commit"] == history["fix"]
    )
    cmd = f"{sys.executable} -c \"print('ok')\""
    result = validate_candidate(repo, fix, cmd, work_root=tmp_path / "val2")
    assert result["status"] == "invalid"


def test_materialize_task_writes_task_yaml(history, tmp_path):
    repo = history["repo"]
    fix = next(
        c
        for c in discover_candidates(repo, since="365d", limit=20)
        if c["commit"] == history["fix"]
    )
    dest = tmp_path / "tasks" / "fix.yaml"
    out = materialize_task(fix, dest)
    assert out.exists()
    data = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert data["base_commit"] == fix["base_commit"]
    assert data["verification"][0]["required"] is True
    assert "a + b" not in data["prompt"]

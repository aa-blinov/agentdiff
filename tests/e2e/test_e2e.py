"""End-to-end: real CLI subprocess flow init -> run -> report -> show (TZ §27).

Agents run only in Docker now, so this flow is gated on a reachable daemon
that relays container stdout (same probe as the integration tests).
"""

import json
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

from agentdiff.sandbox.runner import (
    docker_available,
    docker_streams_output,
    resolve_docker_cli,
)

IMAGE = "python:3.12-slim"
CLI = resolve_docker_cli()
AVAILABLE = docker_available(CLI)
STREAMS = docker_streams_output(IMAGE, CLI) if AVAILABLE else False

pytestmark = [
    pytest.mark.skipif(not AVAILABLE, reason="docker daemon is not available"),
    pytest.mark.skipif(
        not STREAMS,
        reason=(
            "this docker client does not relay container stdout; "
            "set AGENTDIFF_DOCKER_CLI, e.g. 'wsl -e docker'"
        ),
    ),
]


@pytest.fixture(scope="module", autouse=True)
def image_present():
    subprocess.run([*CLI, "pull", "-q", IMAGE], capture_output=True, text=True, timeout=300)


def agentdiff_bin() -> str:
    candidate = Path(sys.executable).parent / (
        "agentdiff.exe" if sys.platform.startswith("win") else "agentdiff"
    )
    assert candidate.exists(), f"agentdiff entry point not found next to interpreter: {candidate}"
    return str(candidate)


def run_cli(cwd, *args):
    return subprocess.run(
        [agentdiff_bin(), *args], cwd=str(cwd), capture_output=True, text=True, timeout=300
    )


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


class _Checker(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)


def test_full_cli_flow(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("def add(a, b):\n    return a - b\n")
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@t.t")
    git(repo, "config", "user.name", "T")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "initial")

    r = run_cli(repo, "init")
    assert r.returncode == 0, r.stdout + r.stderr

    verify = 'python -c "import app; assert app.add(2,3)==5"'
    cfg_path = repo / ".agentdiff" / "benchmark.yaml"
    cfg_path.write_text(
        f"""version: 1
benchmark:
  name: e2e-bench
execution:
  timeout_seconds: 30
sandbox:
  image: {IMAGE}
variants:
  baseline:
    agent: fake
    extra:
      scenario: success
  candidate:
    agent: fake
    extra:
      scenario: success
      patch_files:
        app.py: "def add(a, b):\\n    return a + b\\n"
tasks:
  - id: fix-add
    title: Fix add
    prompt: "Fix add()."
    verification:
      - id: unit
        command: {verify}
report:
  formats: [html, markdown, json]
""",
        encoding="utf-8",
    )

    r = run_cli(repo, "validate", "--json")
    assert r.returncode == 0, r.stdout + r.stderr

    r = run_cli(repo, "run", "--config", str(cfg_path), "--json")
    assert r.returncode == 0, r.stdout + r.stderr
    payload = json.loads(r.stdout.strip().splitlines()[-1])
    exp_id = payload["experiment_id"]

    exp_dir = repo / ".agentdiff" / "experiments" / exp_id
    html_path = exp_dir / "reports" / "index.html"
    assert html_path.exists()
    parser = _Checker()
    parser.feed(html_path.read_text(encoding="utf-8"))
    assert "table" in parser.tags and "html" in parser.tags

    r = run_cli(repo, "show", exp_id, "--json")
    assert r.returncode == 0, r.stdout + r.stderr
    summary = json.loads(r.stdout)
    assert summary["variants"]["candidate"]["success_rate"] == 1.0
    assert summary["variants"]["baseline"]["success_rate"] == 0.0

    r = run_cli(repo, "results", "--json")
    assert r.returncode == 0
    assert any(e["id"] == exp_id for e in json.loads(r.stdout))

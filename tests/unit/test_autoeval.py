"""Auto-eval: agent-proposed criteria, stability filtering, frozen re-runs."""

import json
import subprocess
import sys

import pytest
import yaml

from agentdiff.config.schema import load_config
from agentdiff.orchestrator.autoeval import parse_criteria, run_autoeval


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


GOOD = {
    "id": "adds",
    "kind": "command",
    "command": f'{sys.executable} -c "import app; assert app.add(2,3)==5"',
}
WEAK = {
    "id": "zero",
    "kind": "command",
    "command": f'{sys.executable} -c "import app; assert app.add(0,0)==0"',
}
IMPOSSIBLE = {
    "id": "wrong",
    "kind": "command",
    "command": f'{sys.executable} -c "import app; assert app.add(2,3)==6"',
}
EVIL_PATH = {"id": "evil", "kind": "file", "path": "../evil.txt", "mode": "exists"}
WIPE = {"id": "wipe", "kind": "command", "command": "rm -rf /"}


def make_cfg(tmp_path, repo, proposed):
    candidate_patch = {
        "app.py": "def add(a, b):\n    return a + b\n",
        "criteria.json": json.dumps(proposed),
    }
    text = f"""
version: 1
benchmark:
  name: autoeval-bench
execution:
  timeout_seconds: 60
sandbox:
  image: python:3.12-slim
variants:
  baseline:
    agent: fake
    extra:
      scenario: success
  candidate:
    agent: fake
    extra:
      scenario: success
      patch_files: {json.dumps(candidate_patch)}
tasks:
  - id: fix-add
    title: Fix add
    prompt: "Fix add()."
    verification:
      - id: original
        command: {json.dumps(f'{sys.executable} -c "import app; assert app.add(2,3)==5"')}
        required: true
        role: fail_to_pass
"""
    path = tmp_path / "autoeval.yaml"
    path.write_text(text, encoding="utf-8")
    return load_config(path), path


async def test_autoeval_proposes_filters_and_measures(repo, tmp_path):
    cfg, _path = make_cfg(tmp_path, repo, [GOOD, WEAK, IMPOSSIBLE, EVIL_PATH, WIPE])
    payload = await run_autoeval(
        cfg,
        repo,
        tmp_path / ".agentdiff",
        rounds=2,
        repeats=1,
        stability_repeats=2,
    )
    assert payload["ok"] is True
    task = payload["tasks"][0]
    assert [c["id"] for c in task["stable"]] == ["adds"]
    reasons = {d["id"]: d["reason"] for d in task["dropped"]}
    assert reasons["zero"] == "passes_at_base"
    assert reasons["wrong"] == "fails_on_pilot"
    assert reasons["evil"] == "bad_path"
    assert reasons["wipe"] == "denied_command"
    assert len(payload["rounds"]) == 2
    assert [r["delta_pp"] for r in payload["rounds"]] == [100.0, 100.0]
    # Pooled over both rounds under the same frozen criteria.
    assert payload["pooled"]["baseline"] == {
        "n_success": 0,
        "n_valid": 2,
        "success_rate": 0.0,
    }
    assert payload["pooled"]["candidate"]["n_success"] == 2
    assert payload["pooled_delta_pp"] == 100.0
    assert payload["stable_conclusion"] is True
    assert payload["rounds"][0]["experiment_id"] != payload["rounds"][1]["experiment_id"]


async def test_autoeval_criteria_file_mode(repo, tmp_path):
    cfg, _path = make_cfg(tmp_path, repo, [GOOD])
    criteria_path = repo / "my-criteria.json"
    criteria_path.write_text(json.dumps([GOOD, WEAK]), encoding="utf-8")
    payload = await run_autoeval(
        cfg,
        repo,
        tmp_path / ".agentdiff",
        criteria_file=criteria_path,
        rounds=1,
        repeats=1,
        stability_repeats=2,
    )
    assert payload["ok"] is True
    assert [c["id"] for c in payload["tasks"][0]["stable"]] == ["adds"]
    assert len(payload["rounds"]) == 1


async def test_autoeval_aborts_when_no_stable_criteria(repo, tmp_path):
    cfg, _path = make_cfg(tmp_path, repo, [WEAK])
    payload = await run_autoeval(
        cfg,
        repo,
        tmp_path / ".agentdiff",
        rounds=1,
        repeats=1,
        stability_repeats=2,
    )
    assert payload["ok"] is False
    assert payload["rounds"] == []
    assert "no stable criteria" in payload["reason"]


def test_parse_criteria_extracts_fenced_json_and_dedupes():
    text = "Here is my proposal:\n```json\n" + json.dumps([GOOD, GOOD]) + "\n```\nThanks"
    checks, dropped = parse_criteria(text)
    assert [c.id for c in checks] == ["adds"]
    assert dropped == [{"id": "adds", "reason": "duplicate_id"}]


def test_cli_autoeval_with_criteria_file(repo, tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from agentdiff.cli.app import app

    cfg, cfg_path = make_cfg(tmp_path, repo, [GOOD])
    # CLI loads config from disk; dump the parsed config for a clean file.
    cfg_path.write_text(yaml.safe_dump(cfg.model_dump()), encoding="utf-8")
    criteria_path = repo / "criteria.json"
    criteria_path.write_text(json.dumps([GOOD]), encoding="utf-8")
    monkeypatch.chdir(repo)
    r = CliRunner().invoke(
        app,
        [
            "autoeval",
            "--config",
            str(cfg_path),
            "--criteria-file",
            str(criteria_path),
            "--rounds",
            "1",
            "--repeats",
            "1",
            "--json",
        ],
    )
    assert r.exit_code == 0, r.output
    payload = json.loads(r.output)
    assert payload["ok"] is True
    assert [c["id"] for c in payload["tasks"][0]["stable"]] == ["adds"]
    assert payload["rounds"][0]["delta_pp"] == 100.0

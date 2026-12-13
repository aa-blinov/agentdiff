"""Profile provisioning: clean profile vs clean profile + one skill."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from agentdiff.config.schema import ConfigError, load_config
from agentdiff.orchestrator.engine import run_experiment
from agentdiff.sandbox.runner import DockerRunner
from agentdiff.storage.repository import Repository

PROBE_SCRIPT = (
    "import pathlib;"
    "home = pathlib.Path.home();"
    "skill = (home / '.agents' / 'skills' / 'probe-skill' / 'SKILL.md').exists();"
    "auth = (home / '.local' / 'share' / 'opencode' / 'auth.json').exists();"
    "pathlib.Path('probe.txt').write_text(f'skill={skill} auth={auth}', encoding='utf-8')"
)


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    src = tmp_path / "repo"
    src.mkdir()
    (src / "seed.txt").write_text("seed\n", encoding="utf-8")
    git(src, "init", "-q")
    git(src, "config", "user.email", "t@t.t")
    git(src, "config", "user.name", "T")
    git(src, "add", "-A")
    git(src, "commit", "-qm", "init")
    return src


@pytest.fixture
def skill_and_auth(tmp_path):
    skill = tmp_path / "my-skills" / "probe-skill"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("# probe skill\n", encoding="utf-8")
    auth = tmp_path / "host-auth.json"
    auth.write_text('{"opencode": {}}', encoding="utf-8")
    return skill, auth


def make_cfg(tmp_path, skill, auth, *, sandbox="local"):
    verify = json.dumps(
        sys.executable + " -c \"import pathlib; assert pathlib.Path('probe.txt').exists()\""
    )
    probe_cmd = json.dumps([sys.executable, "-c", PROBE_SCRIPT])
    docker_block = ""
    execution_lines = (
        "  sandbox: local\n  isolate_profile: true\n  provision_skills_to_profile: true\n"
    )
    if sandbox == "docker":
        execution_lines = "  sandbox: docker\n  provision_skills_to_profile: true\n"
        docker_block = "sandbox:\n  image: alpine:3.20\n"
    text = f"""
version: 1
benchmark:
  name: provisioning
execution:
{execution_lines}  timeout_seconds: 60
{docker_block}variants:
  baseline:
    agent: generic
    extra:
      command: {probe_cmd}
  candidate:
    agent: generic
    skills:
      - {skill.as_posix()}
    profile_files:
      ".local/share/opencode/auth.json": {auth.as_posix()}
    extra:
      command: {probe_cmd}
tasks:
  - id: probe
    title: Probe profile contents
    prompt: run the probe
    verification:
      - id: exists
        command: {verify}
        required: true
"""
    path = tmp_path / "benchmark.yaml"
    path.write_text(text, encoding="utf-8")
    return load_config(path)


async def test_local_provisioning_baseline_clean_candidate_plus_one_skill(
    repo, tmp_path, skill_and_auth
):
    skill, auth = skill_and_auth
    cfg = make_cfg(tmp_path, skill, auth)
    state_root = tmp_path / ".agentdiff"
    result = await run_experiment(cfg, repo, state_root=state_root)
    store = Repository(state_root / "state.db")
    runs = {r["variant_name"]: r for r in store.get_runs(result["experiment_id"])}
    assert runs["baseline"]["status"] == "succeeded"
    assert runs["candidate"]["status"] == "succeeded"

    for variant, expected in (
        ("baseline", "skill=False auth=False"),
        ("candidate", "skill=True auth=True"),
    ):
        patch = (Path(runs[variant]["run_dir"]) / "changes.patch").read_text(
            encoding="utf-8", errors="replace"
        )
        assert expected in patch, (variant, patch)
        meta = json.loads(
            (Path(runs[variant]["run_dir"]) / "metadata.json").read_text(encoding="utf-8")
        )
        assert meta["workspace"]["profile_isolated"] is True
        # profiles are cleaned up after the run
        assert not (Path(runs[variant]["run_dir"]) / "agentdiff-profile").exists()

    meta_c = json.loads(
        (Path(runs["candidate"]["run_dir"]) / "metadata.json").read_text(encoding="utf-8")
    )
    assert meta_c["workspace"]["profile_skills"] == ["probe-skill"]


def test_provision_requires_isolation(tmp_path):
    text = """
version: 1
benchmark:
  name: x
execution:
  sandbox: local
  provision_skills_to_profile: true
variants:
  only:
    agent: fake
tasks:
  - id: t
    title: T
    prompt: x
"""
    with pytest.raises(ConfigError, match="provision_skills_to_profile"):
        load_config(text)


def test_profile_files_require_isolation(tmp_path):
    text = """
version: 1
benchmark:
  name: x
execution:
  sandbox: local
variants:
  only:
    agent: fake
    profile_files:
      ".local/share/opencode/auth.json": ./auth.json
tasks:
  - id: t
    title: T
    prompt: x
"""
    with pytest.raises(ConfigError, match="profile_files"):
        load_config(text)


def test_docker_positioning_and_profile_mount_args(tmp_path):
    profile = tmp_path / "prof"
    (profile / ".agents" / "skills").mkdir(parents=True)
    r = DockerRunner(
        image="alpine:3.20",
        workspace=tmp_path,
        cli=["docker"],
        env={"OPENROUTER_API_KEY": "x"},
        profile_dir=profile,
        home="/home/agent",
    )
    joined = " ".join(r.docker_args(["true"]))
    # only the provisioned subtree is mounted, the rest of the image home stays
    assert f"{profile / '.agents'}:/home/agent/.agents" in joined
    assert "HOME=/home/agent" in joined
    # no profile -> no mount/Home override
    r2 = DockerRunner(image="alpine:3.20", workspace=tmp_path, cli=["docker"])
    assert "HOME=" not in " ".join(r2.docker_args(["true"]))


async def test_profile_file_traversal_rejected(repo, tmp_path, skill_and_auth):
    skill, auth = skill_and_auth
    cfg = make_cfg(tmp_path, skill, auth)
    cfg.variants["candidate"].profile_files = {"../evil.txt": str(auth)}
    state_root = tmp_path / ".agentdiff"
    result = await run_experiment(cfg, repo, state_root=state_root)
    store = Repository(state_root / "state.db")
    runs = {r["variant_name"]: r for r in store.get_runs(result["experiment_id"])}
    # provisioning failure is an invalid run, not an agent failure
    assert runs["candidate"]["status"] == "error"
    assert "outside" in (runs["candidate"]["error_message"] or "")
    assert not (tmp_path / "evil.txt").exists()

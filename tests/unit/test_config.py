import pytest

from agentdiff.config.schema import (
    BenchmarkConfig,
    ConfigError,
    expand_env,
    load_config,
    plan_matrix,
)

VALID = """
version: 1
benchmark:
  name: demo
execution:
  repeats: 2
  timeout_seconds: 60
sandbox:
  image: python:3.12-slim
variants:
  baseline:
    agent: fake
  candidate:
    agent: fake
    model: ${TEST_MODEL}
tasks:
  - id: fix-auth
    title: Fix auth
    prompt: |
      Fix it.
    verification:
      - id: tests
        command: pytest -q
        required: true
"""


def test_load_valid_config_and_env_expansion(monkeypatch):
    monkeypatch.setenv("TEST_MODEL", "muse-ember-1.1-free")
    cfg = load_config(VALID)
    assert cfg.benchmark.name == "demo"
    assert cfg.variants["candidate"].model == "muse-ember-1.1-free"
    assert cfg.tasks[0].verification[0].command == "pytest -q"


def test_missing_env_var_is_explicit_error(monkeypatch):
    monkeypatch.delenv("TEST_MODEL", raising=False)
    with pytest.raises(ConfigError, match="TEST_MODEL"):
        load_config(VALID)


def test_expand_env_leaves_plain_text_untouched():
    assert expand_env("no vars here", {}) == "no vars here"
    assert expand_env("${A}-$B", {"A": "1", "B": "2"}) == "1-2"


def test_unknown_field_rejected_with_field_name(monkeypatch):
    monkeypatch.setenv("TEST_MODEL", "m")
    bad = VALID.replace("  name: demo", "  name: demo\n  bogus_field: 1")
    with pytest.raises(ConfigError, match="bogus_field"):
        load_config(bad)


def test_unsafe_yaml_rejected():
    with pytest.raises(ConfigError):
        load_config("version: 1\nbenchmark: !!python/object/apply:os.system ['echo']\n")


def test_invalid_version_rejected(monkeypatch):
    monkeypatch.setenv("TEST_MODEL", "m")
    with pytest.raises(ConfigError, match="version"):
        load_config(VALID.replace("version: 1", "version: 99"))


def test_duplicate_task_ids_rejected(monkeypatch):
    monkeypatch.setenv("TEST_MODEL", "m")
    bad = (
        VALID
        + """  - id: fix-auth
    title: Dup
    prompt: x
"""
    )
    with pytest.raises(ConfigError, match="duplicate"):
        load_config(bad)


def test_no_tasks_rejected():
    bad = VALID.split("tasks:")[0] + "tasks: []\n"
    with pytest.raises(ConfigError):
        load_config(bad)


def test_plan_matrix_size_and_repeat_indices(monkeypatch):
    monkeypatch.setenv("TEST_MODEL", "m")
    cfg = load_config(VALID)
    plan = plan_matrix(cfg)
    # 1 task x 2 variants x 2 repeats
    assert len(plan) == 4
    assert {(p.task_id, p.variant_name, p.repeat) for p in plan} == {
        ("fix-auth", "baseline", 0),
        ("fix-auth", "baseline", 1),
        ("fix-auth", "candidate", 0),
        ("fix-auth", "candidate", 1),
    }


def test_json_schema_generation():
    schema = BenchmarkConfig.model_json_schema()
    assert schema["title"] == "BenchmarkConfig"
    assert "variants" in schema["properties"]


def test_defaults_repeats_one_and_no_sandbox_mode():
    minimal = """
version: 1
benchmark:
  name: minimal
sandbox:
  image: agentdiff-opencode:local
variants:
  baseline:
    agent: fake
tasks:
  - id: t1
    title: T
    prompt: x
"""
    cfg = load_config(minimal)
    assert not hasattr(cfg.execution, "sandbox")
    assert cfg.sandbox.image == "agentdiff-opencode:local"
    assert cfg.execution.repeats == 1
    assert cfg.execution.parallelism == 1


def test_removed_local_options_rejected(monkeypatch):
    monkeypatch.setenv("TEST_MODEL", "m")
    for field in ("  sandbox: local\n", "  isolate_profile: true\n"):
        text = VALID.replace("  repeats: 2\n", "  repeats: 2\n" + field)
        with pytest.raises(ConfigError, match=field.split(":")[0].strip()):
            load_config(text)


def test_image_required():
    minimal = """
version: 1
benchmark:
  name: minimal
variants:
  baseline:
    agent: fake
tasks:
  - id: t1
    title: T
    prompt: x
"""
    with pytest.raises(ConfigError, match="sandbox.image"):
        load_config(minimal)

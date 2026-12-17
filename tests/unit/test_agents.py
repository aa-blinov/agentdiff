import json
import time

import pytest

from agentdiff.agents.base import (
    AgentTimeoutError,
    RunContext,
    UnsupportedCapabilityError,
    validate_variant_capabilities,
)
from agentdiff.agents.claude import ClaudeCodeAdapter
from agentdiff.agents.codex import CodexAdapter
from agentdiff.agents.fake import FakeAgentAdapter
from agentdiff.agents.generic import GenericCliAdapter
from agentdiff.agents.opencode import OpenCodeAdapter
from agentdiff.domain.models import AgentVariant
from agentdiff.metrics.collector import aggregate_tokens, collect_usages


def ctx(tmp_path, timeout=10, runner=None):
    return RunContext(
        run_id="run_1",
        workspace=tmp_path,
        prompt="Fix the bug",
        timeout_seconds=timeout,
        project_root=tmp_path,
        runner=runner,
    )


def variant(**kw):
    return AgentVariant(agent="fake", **kw)


def run_fake(tmp_path, v, timeout=10):
    adapter = FakeAgentAdapter()
    prepared = adapter.prepare(ctx(tmp_path, timeout), v)
    events = list(adapter.execute(ctx(tmp_path, timeout), prepared))
    result = adapter.finalize(ctx(tmp_path, timeout), prepared)
    return events, result


def test_fake_success_writes_files_and_tokens(tmp_path):
    (tmp_path / "skill.txt").write_text("skill-body")
    v = variant(
        extra={
            "scenario": "success",
            "patch_files": {"fixed.py": "x = 1\n"},
            "tokens": {"input": 120, "output": 30},
        }
    )
    events, result = run_fake(tmp_path, v)
    assert (tmp_path / "fixed.py").read_text() == "x = 1\n"
    assert result.exit_code == 0
    usages, cumulative = collect_usages(events)
    total = aggregate_tokens(usages, cumulative)
    assert total.input_tokens == 120
    assert total.output_tokens == 30


def test_fake_missing_tokens(tmp_path):
    v = variant(extra={"scenario": "missing_tokens"})
    events, _ = run_fake(tmp_path, v)
    usages, _ = collect_usages(events)
    assert usages == []


def test_fake_cumulative_usage_not_double_counted(tmp_path):
    v = variant(extra={"scenario": "cumulative"})
    events, _ = run_fake(tmp_path, v)
    usages, cumulative = collect_usages(events)
    assert cumulative is True
    total = aggregate_tokens(usages, cumulative=True)
    assert total.input_tokens == 300


def test_fake_excessive_output_is_capped(tmp_path):
    v = variant(extra={"scenario": "excessive", "patch_files": {"a.txt": "ok"}})
    events, _ = run_fake(tmp_path, v)
    big = [e for e in events if e.event_type == "agent_message"]
    assert big and all(len(str(e.payload)) <= 2200 for e in big)


def test_fake_crash_raises_execution_error(tmp_path):
    from agentdiff.agents.base import AgentExecutionError

    v = variant(extra={"scenario": "crash", "patch_files": {"a.txt": "partial"}})
    adapter = FakeAgentAdapter()
    prepared = adapter.prepare(ctx(tmp_path), v)
    with pytest.raises(AgentExecutionError):
        list(adapter.execute(ctx(tmp_path), prepared))


def test_fake_partial_writes_only_first_file_then_fails(tmp_path):
    from agentdiff.agents.base import AgentExecutionError

    v = variant(
        extra={
            "scenario": "partial",
            "patch_files": {"one.txt": "1", "two.txt": "2"},
        }
    )
    adapter = FakeAgentAdapter()
    prepared = adapter.prepare(ctx(tmp_path), v)
    with pytest.raises(AgentExecutionError):
        list(adapter.execute(ctx(tmp_path), prepared))
    assert (tmp_path / "one.txt").exists()
    assert not (tmp_path / "two.txt").exists()


def test_fake_timeout_is_prompt(tmp_path):
    v = variant(extra={"scenario": "timeout", "delay_seconds": 30})
    adapter = FakeAgentAdapter()
    prepared = adapter.prepare(ctx(tmp_path, timeout=1), v)
    start = time.time()
    with pytest.raises(AgentTimeoutError):
        list(adapter.execute(ctx(tmp_path, timeout=1), prepared))
    assert time.time() - start < 5


def test_fake_path_traversal_in_patch_files_rejected(tmp_path):
    v = variant(extra={"patch_files": {"../evil.txt": "x"}})
    adapter = FakeAgentAdapter()
    prepared = adapter.prepare(ctx(tmp_path), v)
    with pytest.raises(ValueError):
        list(adapter.execute(ctx(tmp_path), prepared))


def test_opencode_command_shape(tmp_path):
    adapter = OpenCodeAdapter()
    v = AgentVariant(agent="opencode", model="opencode-go/muse-ember-1.1-free")
    prepared = adapter.prepare(ctx(tmp_path), v)
    cmd = adapter.build_command(ctx(tmp_path), prepared)
    assert cmd[0] == "opencode"
    assert "run" in cmd
    assert "--format" in cmd and "json" in cmd
    assert "--model" in cmd and "opencode-go/muse-ember-1.1-free" in cmd
    assert any("Fix the bug" in part for part in cmd)
    assert all(isinstance(p, str) for p in cmd)  # argv list, never a shell string


def test_codex_command_shape(tmp_path):
    adapter = CodexAdapter()
    v = AgentVariant(agent="codex", model="gpt-5-codex")
    prepared = adapter.prepare(ctx(tmp_path), v)
    cmd = adapter.build_command(ctx(tmp_path), prepared)
    assert cmd[0] == "codex"
    assert "exec" in cmd
    assert "--json" in cmd
    assert "-m" in cmd and "gpt-5-codex" in cmd
    assert any("Fix the bug" in part for part in cmd)


def test_opencode_json_line_parsing():
    adapter = OpenCodeAdapter()
    lines = [
        json.dumps({"type": "step_start", "sessionID": "s1"}),
        json.dumps(
            {
                "type": "step_finish",
                "part": {"tokens": {"input": 10, "output": 5, "reasoning": 2}},
            }
        ),
        json.dumps({"type": "text", "part": {"text": "hello"}}),
        "plain non-json line",
        "{broken json",
    ]
    events = []
    for line in lines:
        events.extend(adapter.parse_line(line))
    usages, _ = collect_usages([e for e in events if e.event_type == "token_usage"])
    assert aggregate_tokens(usages).total == 17
    kinds = [e.event_type for e in events]
    assert "agent_message" in kinds
    assert "raw" in kinds


def test_opencode_parser_extracts_reported_cost():
    # Verified against real `opencode run --format json` output (step_finish shape).
    adapter = OpenCodeAdapter()
    line = json.dumps(
        {
            "type": "step_finish",
            "part": {
                "type": "step-finish",
                "cost": 0.0042,
                "tokens": {
                    "input": 262,
                    "output": 10,
                    "reasoning": 5,
                    "cache": {"read": 9844, "write": 0},
                },
            },
        }
    )
    events = adapter.parse_line(line)
    usage_events = [e for e in events if e.event_type == "token_usage"]
    assert usage_events
    assert usage_events[0].payload["cost_usd_reported"] == 0.0042
    assert usage_events[0].payload["cached"] == 9844
    from agentdiff.metrics.collector import reported_cost_usd

    assert reported_cost_usd(events) == 0.0042


def test_reported_cost_none_when_absent():
    from agentdiff.events.model import AgentEvent
    from agentdiff.metrics.collector import reported_cost_usd

    assert (
        reported_cost_usd(
            [AgentEvent(event_type="agent_message", source="x", payload={"text": "hi"})]
        )
        is None
    )


def test_codex_json_line_parsing():
    adapter = CodexAdapter()
    lines = [
        json.dumps({"type": "thread.started", "thread_id": "t1"}),
        json.dumps(
            {
                "type": "item.completed",
                "item": {"id": "i1", "type": "agent_message", "text": "done"},
            }
        ),
        json.dumps(
            {
                "type": "turn.completed",
                "usage": {"input_tokens": 100, "output_tokens": 20, "cached_input_tokens": 5},
            }
        ),
    ]
    events = []
    for line in lines:
        events.extend(adapter.parse_line(line))
    usages, _ = collect_usages(events)
    total = aggregate_tokens(usages)
    assert total.input_tokens == 100
    assert total.cached_input_tokens == 5
    assert any(e.event_type == "agent_message" for e in events)


def test_generic_command_placeholder_substitution(tmp_path):
    adapter = GenericCliAdapter()
    v = AgentVariant(
        agent="generic",
        model="m1",
        extra={"command": ["myagent", "--model", "{model}", "{prompt}"]},
    )
    prepared = adapter.prepare(ctx(tmp_path), v)
    cmd = adapter.build_command(ctx(tmp_path), prepared)
    assert cmd == ["myagent", "--model", "m1", "Fix the bug"]


def test_generic_without_command_rejected(tmp_path):
    adapter = GenericCliAdapter()
    v = AgentVariant(agent="generic")
    with pytest.raises(Exception, match="command"):
        adapter.prepare(ctx(tmp_path), v)


def test_generic_runs_real_subprocess(tmp_path, host_runner):
    import sys

    adapter = GenericCliAdapter()
    script = "import pathlib; pathlib.Path('out.txt').write_text('ran'); print('ran-ok')"
    v = AgentVariant(
        agent="generic",
        extra={"command": [sys.executable, "-c", script]},
    )
    prepared = adapter.prepare(ctx(tmp_path, runner=host_runner), v)
    events = list(adapter.execute(ctx(tmp_path, runner=host_runner), prepared))
    result = adapter.finalize(ctx(tmp_path, runner=host_runner), prepared)
    assert result.exit_code == 0
    assert (tmp_path / "out.txt").read_text() == "ran"
    assert events  # at least raw/agent events collected (may be empty stdout)


def test_generic_handles_utf8_output_on_non_utf8_locale(tmp_path, host_runner):
    # Regression (real smoke): Russian Windows default encoding is cp1251, while
    # coding-agent CLIs emit UTF-8. Decoding stdout with the locale encoding killed
    # the reader thread and turned runs into timeouts.
    import sys

    adapter = GenericCliAdapter()
    script = "import sys; sys.stdout.buffer.write('café → ok\\n'.encode('utf-8')); sys.stdout.buffer.flush()"
    v = AgentVariant(agent="generic", extra={"command": [sys.executable, "-c", script]})
    prepared = adapter.prepare(ctx(tmp_path, runner=host_runner), v)
    events = list(adapter.execute(ctx(tmp_path, runner=host_runner), prepared))
    result = adapter.finalize(ctx(tmp_path, runner=host_runner), prepared)
    assert result.exit_code == 0
    texts = " ".join(str(e.payload.get("text", "")) for e in events)
    assert "café" in texts


def test_generic_nonzero_exit_is_execution_error(tmp_path, host_runner):
    import sys

    from agentdiff.agents.base import AgentExecutionError

    adapter = GenericCliAdapter()
    v = AgentVariant(
        agent="generic",
        extra={"command": [sys.executable, "-c", "raise SystemExit(7)"]},
    )
    prepared = adapter.prepare(ctx(tmp_path, runner=host_runner), v)
    list(adapter.execute(ctx(tmp_path, runner=host_runner), prepared))
    with pytest.raises(AgentExecutionError):
        adapter.finalize(ctx(tmp_path, runner=host_runner), prepared)


def test_generic_without_docker_runner_is_refused(tmp_path):
    import sys

    from agentdiff.agents.base import AgentExecutionError

    adapter = GenericCliAdapter()
    v = AgentVariant(
        agent="generic",
        extra={"command": [sys.executable, "-c", "print('should not run')"]},
    )
    prepared = adapter.prepare(ctx(tmp_path), v)
    with pytest.raises(AgentExecutionError, match="docker runner is required"):
        list(adapter.execute(ctx(tmp_path), prepared))


def test_capability_validation_rejects_unsupported_skill(tmp_path):
    adapter = ClaudeCodeAdapter()
    caps = adapter.capabilities()
    v = AgentVariant(agent="claude-code", skills=["./skill"])
    with pytest.raises(UnsupportedCapabilityError):
        validate_variant_capabilities(v, caps)


def test_claude_execute_is_honest_about_unverified_flags(tmp_path):
    adapter = ClaudeCodeAdapter()
    v = AgentVariant(agent="claude-code")
    prepared = adapter.prepare(ctx(tmp_path), v)
    with pytest.raises(UnsupportedCapabilityError, match="not verified"):
        list(adapter.execute(ctx(tmp_path), prepared))


def test_detect_missing_binary(tmp_path, monkeypatch):
    adapter = OpenCodeAdapter()
    monkeypatch.setattr("agentdiff.agents.base.shutil.which", lambda x: None)
    det = adapter.detect()
    assert det.installed is False
    assert det.version is None

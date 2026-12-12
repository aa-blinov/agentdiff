import json

from agentdiff.domain.models import RunStatus, TokenUsage
from agentdiff.events.model import AgentEvent, EventWriter, read_events
from agentdiff.metrics.collector import aggregate_tokens, estimate_cost_usd
from agentdiff.metrics.stats import (
    paired_success_delta,
    summarize_variant,
    wilson_interval,
)
from agentdiff.security.redact import redact, redact_obj


def test_redact_known_secret_shapes():
    text = "key=oc_sk_11112222333344445555666677778888 and AKIAIOSFODNN7EXAMPLE and ghp_1234567890abcdefghij1234567890abcd"
    out = redact(text)
    assert "oc_sk_" not in out
    assert "AKIA" not in out
    assert "ghp_" not in out
    assert "[REDACTED]" in out


def test_redact_obj_keeps_numeric_token_counts():
    # Regression: keys like input_tokens contain "token" but numeric values are metrics, not secrets.
    obj = {"input_tokens": 100, "usage": {"output_tokens": 5}}
    out = redact_obj(obj)
    assert out == {"input_tokens": 100, "usage": {"output_tokens": 5}}


def test_redact_obj_by_key_and_value():
    obj = {"api_key": "whatever", "nested": {"password": "p"}, "ok": "hello"}
    out = redact_obj(obj)
    assert out["api_key"] == "[REDACTED]"
    assert out["nested"]["password"] == "[REDACTED]"
    assert out["ok"] == "hello"


def test_event_writer_roundtrip_and_sequence(tmp_path):
    path = tmp_path / "events.jsonl"
    w = EventWriter(path, run_id="run_1")
    w.write(AgentEvent(event_type="run_started", source="fake"))
    w.write(AgentEvent(event_type="token_usage", source="fake", payload={"input": 10}))
    events = list(read_events(path))
    assert [e.sequence for e in events] == [0, 1]
    assert events[1].payload["input"] == 10
    assert events[0].schema_version == 1
    # file is valid JSONL
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert json.loads(lines[0])["run_id"] == "run_1"


def test_event_size_cap_truncates_payload():
    w_events = AgentEvent(event_type="agent_message", source="fake", payload={"text": "x" * 5000})
    assert len(w_events.payload["text"]) <= 2048


def test_token_aggregation_delta_events():
    usages = [
        TokenUsage(input_tokens=100, output_tokens=10),
        TokenUsage(input_tokens=50, output_tokens=5),
    ]
    total = aggregate_tokens(usages)
    assert total.input_tokens == 150
    assert total.output_tokens == 15


def test_token_aggregation_cumulative_events_not_double_counted():
    # Cumulative usage events carry running totals; take the max per field, not the sum.
    usages = [
        TokenUsage(input_tokens=100, output_tokens=10),
        TokenUsage(input_tokens=100, output_tokens=10),
        TokenUsage(input_tokens=250, output_tokens=40),
    ]
    total = aggregate_tokens(usages, cumulative=True)
    assert total.input_tokens == 250
    assert total.output_tokens == 40


def test_cost_estimation_and_unknown_model():
    usage = TokenUsage(input_tokens=1_000_000, output_tokens=1_000_000)
    prices = {"m": {"input_per_mtok": 2.0, "output_per_mtok": 4.0}}
    assert estimate_cost_usd(usage, "m", prices) == 6.0
    assert estimate_cost_usd(usage, "unknown-model", prices) is None


def _run(status, duration=10.0, tokens=100, cost=None):
    return {
        "status": status,
        "duration_seconds": duration,
        "tokens": {"total": tokens} if tokens is not None else None,
        "cost_usd": cost,
    }


def test_summarize_variant_success_and_median():
    runs = [
        _run(RunStatus.SUCCEEDED, 10, 100, 0.5),
        _run(RunStatus.SUCCEEDED, 20, 200, 0.5),
        _run(RunStatus.FAILED, 30, 300, 0.5),
        _run(RunStatus.ERROR, 5, 50, None),
    ]
    s = summarize_variant(runs)
    # ERROR runs are invalid: excluded from success-rate denominator, counted separately.
    assert s["n"] == 4
    assert s["n_valid"] == 3
    assert s["n_invalid"] == 1
    assert abs(s["success_rate"] - 2 / 3) < 1e-9
    assert s["median_duration_seconds"] == 20.0
    assert s["total_cost_usd"] == 1.5  # unknown cost not treated as 0 in coverage flag
    assert s["cost_known_runs"] == 3


def test_wilson_interval_bounds():
    lo, hi = wilson_interval(8, 10)
    assert 0.4 < lo < 0.8 < hi <= 1.0


def test_paired_delta_and_insufficient_evidence():
    base = {"t1": [True, True], "t2": [False, True]}
    cand = {"t1": [True, True], "t2": [True, True]}
    paired = paired_success_delta(base, cand)
    # t1: 1.0 vs 1.0; t2: 0.5 vs 1.0 -> mean delta +25pp
    assert abs(paired["delta_success_rate_pp"] - 25.0) < 1e-9
    assert paired["sufficient"] is False  # only 2 paired tasks
    assert "Insufficient evidence" in paired["note"]


def test_summarize_empty_runs():
    s = summarize_variant([])
    assert s["n"] == 0
    assert s["success_rate"] is None

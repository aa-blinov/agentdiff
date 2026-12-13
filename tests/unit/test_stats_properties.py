"""Property-based tests for the statistics layer (Hypothesis).

These assert invariants that must hold for every input, complementing the
hand-computed examples in test_stats_rigor.py.
"""

from hypothesis import given, settings
from hypothesis import strategies as st

from agentdiff.domain.models import TokenUsage
from agentdiff.metrics.collector import aggregate_tokens, estimate_cost_usd
from agentdiff.metrics.stats import (
    holm_adjust,
    mcnemar_exact,
    paired_bootstrap_ci,
    risk_difference,
    summarise_pairing,
    wilson_interval,
)

small_int = st.integers(min_value=0, max_value=60)
p_values = st.lists(st.floats(min_value=0.0, max_value=1.0), max_size=12)


@given(b=small_int, c=small_int)
@settings(max_examples=200)
def test_mcnemar_bounds_symmetry_and_trivial_cases(b, c):
    p = mcnemar_exact(b, c)
    assert 0.0 <= p <= 1.0
    assert p == mcnemar_exact(c, b)
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(b, b) == 1.0


@given(n=st.integers(min_value=1, max_value=40))
@settings(max_examples=100)
def test_mcnemar_all_one_way_shrinks_with_n(n):
    # p(0, n) = 2 / 2^n is strictly decreasing in n
    assert mcnemar_exact(0, n + 1) < mcnemar_exact(0, n)


@given(successes=small_int, n=st.integers(min_value=1, max_value=120))
@settings(max_examples=200)
def test_wilson_contains_estimate_and_stays_in_unit(successes, n):
    successes = min(successes, n)
    lo, hi = wilson_interval(successes, n)
    assert 0.0 <= lo <= hi <= 1.0
    assert lo <= successes / n <= hi


@given(p_values)
@settings(max_examples=200)
def test_holm_adjust_invariants(pvals):
    adjusted = holm_adjust(pvals)
    assert len(adjusted) == len(pvals)
    for raw, adj in zip(pvals, adjusted):
        assert 0.0 <= adj <= 1.0
        assert adj >= raw
    # order preservation: larger raw p never gets a smaller adjusted p
    pairs = sorted(zip(pvals, adjusted))
    adj_in_order = [a for _, a in pairs]
    assert adj_in_order == sorted(adj_in_order)


@st.composite
def paired_inputs(draw):
    n_tasks = draw(st.integers(min_value=1, max_value=6))
    baseline, candidate = {}, {}
    for i in range(n_tasks):
        reps = draw(st.integers(min_value=1, max_value=3))
        baseline[f"t{i}"] = draw(st.lists(st.booleans(), min_size=reps, max_size=reps))
        candidate[f"t{i}"] = draw(st.lists(st.booleans(), min_size=reps, max_size=reps))
    return baseline, candidate


@given(data=paired_inputs())
@settings(max_examples=120, deadline=None)
def test_paired_bootstrap_invariants(data):
    baseline, candidate = data
    result = paired_bootstrap_ci(baseline, candidate, n_resamples=200, seed=3)
    assert result is not None
    lo, hi, mid = result
    assert -100.0 <= lo <= mid <= hi <= 100.0
    deltas = [
        (sum(candidate[t]) / len(candidate[t]) - sum(baseline[t]) / len(baseline[t])) * 100.0
        for t in baseline
    ]
    assert abs(mid - sum(deltas) / len(deltas)) < 1e-4  # mid is rounded to 4dp


@given(data=paired_inputs())
@settings(max_examples=120, deadline=None)
def test_summarise_pairing_delta_is_task_mean(data):
    baseline, candidate = data
    out = summarise_pairing(baseline, candidate, n_resamples=200, seed=1)
    deltas = [
        (sum(candidate[t]) / len(candidate[t]) - sum(baseline[t]) / len(baseline[t])) * 100.0
        for t in baseline
    ]
    assert out["delta_pp"] == round(sum(deltas) / len(deltas), 4) or out["delta_pp"] == round(
        sum(deltas) / len(deltas), 4
    )
    assert out["paired_tasks"] == len(baseline)
    if out["test"] == "mcnemar_exact":
        total = out["discordant_candidate_only"] + out["discordant_baseline_only"]
        assert total <= len(baseline)
        assert out["p_value"] is not None and 0.0 <= out["p_value"] <= 1.0


@given(
    cs=small_int,
    cn=st.integers(min_value=0, max_value=60),
    bs=small_int,
    bn=st.integers(min_value=0, max_value=60),
)
@settings(max_examples=200)
def test_risk_difference_bounds(cs, cn, bs, bn):
    rd = risk_difference(min(cs, cn), cn, min(bs, bn), bn)
    assert rd is None or -1.0 <= rd <= 1.0


@st.composite
def usages(draw):
    return draw(
        st.lists(
            st.builds(
                TokenUsage,
                input_tokens=st.integers(min_value=0, max_value=10_000),
                output_tokens=st.integers(min_value=0, max_value=10_000),
                cached_input_tokens=st.integers(min_value=0, max_value=10_000),
                cache_creation_tokens=st.integers(min_value=0, max_value=10_000),
                reasoning_tokens=st.integers(min_value=0, max_value=10_000),
            ),
            max_size=8,
        )
    )


@given(items=usages())
@settings(max_examples=150)
def test_aggregate_tokens_sum_and_cumulative(items):
    summed = aggregate_tokens(items)
    assert summed.input_tokens == sum(u.input_tokens for u in items)
    assert summed.output_tokens == sum(u.output_tokens for u in items)
    cum = aggregate_tokens(items, cumulative=True)
    if items:
        assert cum.input_tokens == max(u.input_tokens for u in items)
        assert cum.reasoning_tokens == max(u.reasoning_tokens for u in items)


@given(
    inp=st.integers(min_value=0, max_value=100_000),
    outp=st.integers(min_value=0, max_value=100_000),
)
@settings(max_examples=150)
def test_estimate_cost_scales_linearly(inp, outp):
    prices = {"m": {"input_per_mtok": 2.0, "output_per_mtok": 4.0}}
    one = estimate_cost_usd(TokenUsage(input_tokens=inp, output_tokens=outp), "m", prices)
    double = estimate_cost_usd(
        TokenUsage(input_tokens=inp * 2, output_tokens=outp * 2), "m", prices
    )
    assert one is not None and double is not None
    assert abs(double - 2 * one) < 1e-6
    assert estimate_cost_usd(TokenUsage(input_tokens=inp), "missing", prices) is None

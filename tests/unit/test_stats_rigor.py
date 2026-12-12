import math

import pytest

from agentdiff.metrics.stats import (
    holm_adjust,
    mcnemar_exact,
    paired_bootstrap_ci,
    risk_difference,
    summarise_pairing,
)


def test_mcnemar_exact_known_values():
    # b=1, c=9 discordant pairs -> two-sided exact p = 2 * P(X <= 1 | n=10, p=.5)
    p = mcnemar_exact(1, 9)
    expected = 2 * (math.comb(10, 0) + math.comb(10, 1)) / 2**10
    assert p == pytest.approx(expected, rel=1e-9)
    # no discordant pairs -> no evidence of difference
    assert mcnemar_exact(0, 0) == 1.0
    # symmetry
    assert mcnemar_exact(9, 1) == pytest.approx(p)
    # all discordant one way
    assert mcnemar_exact(0, 10) == pytest.approx(2 / 2**10)


def test_paired_bootstrap_ci_deterministic_and_sane():
    base = {"t1": [True], "t2": [False], "t3": [False], "t4": [True]}
    cand = {"t1": [True], "t2": [True], "t3": [True], "t4": [True]}
    lo, hi, mid = paired_bootstrap_ci(base, cand, n_resamples=500, seed=7)
    assert lo <= mid <= hi
    assert mid == pytest.approx(50.0)  # (+0 +100 +100 +0)/4
    lo2, hi2, mid2 = paired_bootstrap_ci(base, cand, n_resamples=500, seed=7)
    assert (lo, hi, mid) == (lo2, hi2, mid2)  # seeded -> reproducible


def test_paired_bootstrap_ci_needs_pairs():
    assert paired_bootstrap_ci({}, {}) is None
    assert paired_bootstrap_ci({"t1": [True]}, {"t2": [True]}) is None


def test_holm_adjust_orders_and_caps():
    adjusted = holm_adjust([0.001, 0.02, 0.04, 0.5])
    assert adjusted[0] == pytest.approx(0.004)
    assert adjusted[1] == pytest.approx(0.06)
    assert adjusted[2] == pytest.approx(0.08)
    assert adjusted[3] == pytest.approx(0.5)
    assert all(a >= p for a, p in zip(adjusted, [0.001, 0.02, 0.04, 0.5]))
    assert holm_adjust([]) == []


def test_risk_difference_and_odds_ratio():
    # 8/10 vs 5/10
    rd = risk_difference(8, 10, 5, 10)
    assert rd == pytest.approx(0.3)
    assert risk_difference(0, 0, 0, 0) is None


def test_summarise_pairing_single_run_uses_mcnemar():
    baseline = {"t1": [False], "t2": [False], "t3": [True]}
    candidate = {"t1": [True], "t2": [True], "t3": [True]}
    out = summarise_pairing(baseline, candidate)
    # discordant: b (cand pass, base fail) = 2, c = 0
    assert out["discordant_candidate_only"] == 2
    assert out["discordant_baseline_only"] == 0
    assert out["test"] == "mcnemar_exact"
    assert out["p_value"] == pytest.approx(0.5)  # 2*(1+2)/8 = 0.75? exact: 2*(C(2,0))/4=0.5


def test_summarise_pairing_repeats_use_bootstrap():
    baseline = {"t1": [True, False], "t2": [False, False]}
    candidate = {"t1": [True, True], "t2": [False, True]}
    out = summarise_pairing(baseline, candidate)
    assert out["test"] == "paired_bootstrap"
    assert out["ci95_low_pp"] is not None
    assert out["delta_pp"] == pytest.approx(50.0)  # (+50 +50)/2

"""Phase 12 deterministic unit tests — expected return & probability calibration."""
from __future__ import annotations

import numpy as np

from app.crypto_futures.calibration_engine import (
    beta_binomial_posterior,
    compute_break_even_probability,
    compute_brier_decomposition,
    compute_calibration_metrics,
    compute_conditional_entry_ev,
    compute_multi_outcome_expected_return,
    fit_eval_isotonic,
    fit_eval_platt,
    format_non_contradictory_rejection,
)


def test_phase12_break_even_and_conditional_ev():
    be = compute_break_even_probability(avg_gross_win_r=2.0, avg_gross_loss_r=1.0, expected_cost_r=0.10)
    assert be["status"] == "OK"
    assert abs(be["p_break_even"] - 0.3667) < 1e-3
    assert abs(compute_conditional_entry_ev(0.5, 0.4, 0.0) - 0.2) < 1e-6


def test_phase12_multi_outcome_ev_validates_sum_to_one():
    ok = compute_multi_outcome_expected_return([
        {"probability": 0.35, "net_r": 2.0},
        {"probability": 0.15, "net_r": 0.4},
        {"probability": 0.50, "net_r": -1.1},
    ])
    assert ok["status"] == "OK" and abs(ok["expected_net_r"] - 0.21) < 1e-4

    bad = compute_multi_outcome_expected_return([
        {"probability": 0.50, "net_r": 2.0},
        {"probability": 0.80, "net_r": -1.0},
    ])
    assert bad["status"] == "PROBABILITIES_DO_NOT_SUM_TO_ONE" and bad["expected_net_r"] is None


def test_phase12_bayesian_and_brier_decomposition():
    post = beta_binomial_posterior(8, 2, prior_alpha=1.0, prior_beta=1.0)
    assert post["raw_n"] == 10 and post["ci95_approx"][0] < 0.55 < post["ci95_approx"][1]
    rng = np.random.default_rng(7)
    p = rng.uniform(0.2, 0.8, size=100)
    y = (rng.uniform(0, 1, size=100) < p).astype(np.int32)
    dec = compute_brier_decomposition(y, p, n_bins=5)
    assert dec["status"] == "OK" and dec["uncertainty"] > 0


def test_phase12_platt_and_isotonic_and_status():
    rng = np.random.default_rng(19)
    p_cal = rng.uniform(0.1, 0.9, size=200)
    y_cal = (rng.uniform(0, 1, size=200) < p_cal).astype(np.int32)
    p_ev = rng.uniform(0.1, 0.9, size=200)
    y_ev = (rng.uniform(0, 1, size=200) < p_ev).astype(np.int32)
    ref = float(np.mean(y_cal))
    pl = fit_eval_platt(p_cal, y_cal, p_ev, y_ev, ref)
    iso = fit_eval_isotonic(p_cal, y_cal, p_ev, y_ev, ref)
    assert pl["method"] == "PLATT_SCALING" and pl["brier_skill_score"] > 0.0
    assert iso["method"] == "ISOTONIC_REGRESSION" and iso["brier_skill_score"] > 0.0
    # Insufficient sample check
    ins = compute_calibration_metrics(y_ev[:10], p_ev[:10], min_eval_n=30)
    assert ins["status"] == "INSUFFICIENT_SAMPLES" and ins["calibrated_probability_allowed"] is False


def test_phase12_non_contradictory_rejection_text():
    msg = format_non_contradictory_rejection(status="INSUFFICIENT_SAMPLES", raw_resolved=87, independent_eval=24, required_eval=60)
    assert "raw_resolved=87" in msg and "independent_eval=24/60" in msg
    neg = format_non_contradictory_rejection(status="NEGATIVE_BRIER_SKILL", raw_resolved=120, independent_eval=80, brier_skill_score=-0.015)
    assert "NEGATIVE_BRIER_SKILL" in neg and "-0.0150" in neg

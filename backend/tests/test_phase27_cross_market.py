"""Deterministic unit tests for Phase 27 Cross-Market Intelligence Engine."""

from __future__ import annotations

import numpy as np

from app.core.cross_market_engine import (
    CROSS_MARKET_VERSION,
    SAFETY_LOCK,
    build_moti_cross_market_summary,
    check_stablecoin_depeg,
    classify_rotation_quadrant,
    classify_systemic_risk,
    compute_dynamic_beta_and_residual,
    compute_lagged_correlation,
    compute_market_breadth,
    normalize_funding_rate_8h,
)


def test_safety_lock_breadth_and_missing_exclusion() -> None:
    assert CROSS_MARKET_VERSION == "cf-cross-market-v27.0.0"
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["min_reward_risk"] == 1.80

    # Missing instruments must NOT be counted as neutral observations
    br = compute_market_breadth([1.0, -0.5, 0.2, None, None], eligible_count=5, above_ema20_flags=[True, False, True, None, None])
    assert br["observed_count"] == 3
    assert br["missing_count"] == 2
    assert br["advancing"] == 2 and br["declining"] == 1
    assert br["ad_ratio"] == 2.0
    assert br["pct_above_ema20"] == 66.67


def test_beta_rotation_funding_depeg_systemic_and_leadlag() -> None:
    rng = np.random.default_rng(27)
    btc = rng.normal(0, 1.0, 120)
    alt = 1.2 * btc + rng.normal(0, 0.3, 120)
    b = compute_dynamic_beta_and_residual(alt, btc)
    assert b["status"] == "OK"
    assert 0.9 < b["beta"] < 1.5
    assert b["correlation"] > 0.85

    q = classify_rotation_quadrant(1.5, 0.8)
    assert q["quadrant"] == "LEADING" and q["evidence_type"] == "INFERRED_ROTATION"
    assert classify_rotation_quadrant(-1.0, 0.5)["quadrant"] == "IMPROVING"
    assert classify_rotation_quadrant(1.0, -0.5)["quadrant"] == "WEAKENING"
    assert classify_rotation_quadrant(-1.0, -0.5)["quadrant"] == "LAGGING"

    assert abs(normalize_funding_rate_8h(0.0001, interval_hours=4.0) - 0.0002) < 1e-12
    assert check_stablecoin_depeg(1.0005)["status"] == "NORMAL"
    assert check_stablecoin_depeg(0.995)["status"] == "CAUTION_DEPEG"
    assert check_stablecoin_depeg(0.985)["status"] == "CRITICAL_DEPEG"

    assert classify_systemic_risk(data_available=False)["level"] == "UNCERTAIN"
    assert classify_systemic_risk(btc_vol_ratio=3.5, pct_declining=85.0, avg_pairwise_corr=0.9)["level"] == "CRITICAL"

    ll = compute_lagged_correlation(btc, np.concatenate(([0.0], btc[:-1])), max_lag=3)
    assert ll[0]["lag"] == 1 and ll[0]["corr"] > 0.95

    moti = build_moti_cross_market_summary(breadth_pct_adv=35.71, systemic_level="NORMAL", best_ablation_name="D_COMBINED_CROSS_MARKET", best_ablation_auc=0.5718)
    assert moti.startswith("Hi Vishesh!")
    assert "35.71%" in moti
    assert "0.5718" in moti

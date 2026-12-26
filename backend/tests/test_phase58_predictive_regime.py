"""Phase 58: Predictive Market Regime, Volatility & Liquidity Stress tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from app.core.phase58_predictive_regime import (
    SAFETY_LOCK,
    PredictiveMarketRegimeEngine,
    build_transition_matrix,
    calc_depth_reduction_pct,
    calc_net_reward_risk_p58,
    calc_regime_weighted_expectancy,
    calc_spread_multiplier,
    check_regime_feature_causality,
    check_volatility_availability,
    classify_regime_duration_censoring,
    evaluate_37_gates,
    ewma_volatility_forecast,
    format_moti_phase58_summary,
    parkinson_volatility,
    separate_observed_vs_forecast,
    validate_regime_probabilities,
)


def test_phase58_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section121_fixtures_a_to_l() -> None:
    # Fixture A: coherent probs sum to 1.00
    assert validate_regime_probabilities({"BULL": 0.60, "BEAR": 0.15, "RANGE": 0.25})["valid"] is True
    assert validate_regime_probabilities({"BULL": 0.60, "BEAR": 0.60})["valid"] is False

    # Fixture B: 100k -> 40k = 60% reduction
    assert calc_depth_reduction_pct(100_000.0, 40_000.0) == 60.0

    # Fixture C: 2 bps -> 8 bps = 4.0x
    assert calc_spread_multiplier(2.0, 8.0) == 4.0

    # Fixture D: forecast != observed
    d = separate_observed_vs_forecast("BEARISH", "BULLISH")
    assert d["forecast_is_observed"] is False
    assert d["regime_transition_predicted"] is True

    # Fixture E: smoothed states rejected
    assert check_regime_feature_causality(True)["valid"] is False
    assert check_regime_feature_causality(False)["valid"] is True

    # Fixture F: 37 / 23 = 1.6087 < 1.80 -> reject
    f = calc_net_reward_risk_p58(40.0, 20.0, 3.0, min_rr=1.80)
    assert f["net_reward_risk"] == 1.6087
    assert f["qualified"] is False

    # Fixture G: 0.60*0.50 + 0.15*(-0.80) + 0.25*(-0.10) = +0.155R, still not certified
    g = calc_regime_weighted_expectancy(
        {"BULL": 0.60, "BEAR": 0.15, "RANGE": 0.25},
        {"BULL": 0.50, "BEAR": -0.80, "RANGE": -0.10},
    )
    assert g["expected_return_r"] == 0.155
    assert g["certified"] is False

    # Fixture H: missing vol forecast -> WAIT
    assert check_volatility_availability(None)["decision"] == "WAIT"

    # Fixture K: unfinished regime duration -> RIGHT_CENSORED
    k = classify_regime_duration_censoring(False, 12)
    assert k["right_censored"] is True
    assert k["status"] == "RIGHT_CENSORED"


def test_volatility_transitions_engine_and_moti() -> None:
    high = np.array([102.0, 103.0, 101.5])
    low = np.array([99.0, 100.0, 99.5])
    pv = parkinson_volatility(high, low)
    assert len(pv) == 3 and np.all(pv > 0)

    ev = ewma_volatility_forecast(np.array([0.01, -0.02, 0.015, -0.005, 0.008]))
    assert ev > 0

    tm = build_transition_matrix(["BULL", "BULL", "RANGE", "BEAR", "BULL"], ["BULL", "RANGE", "BEAR"])
    assert abs(sum(tm["BULL"].values()) - 1.0) < 0.01

    hs = PredictiveMarketRegimeEngine().health_status()
    assert len(hs["sub_engines"]) == 10

    g = evaluate_37_gates({"G01_dependency_recovery": True, "G23_positive_net_expectancy": False})
    assert g["manual_status"] == "MANUAL_SIGNAL_NOT_READY"
    assert g["economic_edge_status"] == "NO_VALIDATED_ECONOMIC_EDGE"
    assert g["final_signal"] == "WAIT"
    assert g["real_execution_authorized"] is False

    msg = format_moti_phase58_summary({"regime_models": 2, "vol_models": 4})
    assert msg.startswith("Hi Vishesh!")
    assert "live trading remains disabled" in msg.lower()


def test_phase58_artifacts_exist() -> None:
    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    artifacts = list(docs_dir.glob("PHASE_58_*"))
    assert len(artifacts) == 64, f"Expected 64 Phase 58 artifacts, found {len(artifacts)}"
    for fp in artifacts:
        assert fp.stat().st_size > 80, f"Artifact too small: {fp.name}"

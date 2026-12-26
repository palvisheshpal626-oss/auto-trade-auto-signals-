"""Phase 48: Multi-Horizon AI Prediction, Quantile Forecasting & Ensemble tests."""

from __future__ import annotations

from pathlib import Path

from app.core.phase48_multi_horizon_ai import (
    SAFETY_LOCK,
    calc_candidate_expected_r,
    calc_expected_net_r,
    forecast_point_price,
    forecast_price_range,
    format_moti_phase48_summary,
    is_outcome_available_for_learning,
    resolve_model_disagreement,
    sanitize_calibrated_probability,
)


def test_phase48_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section117_fixture_a_point_forecast() -> None:
    assert forecast_point_price(100.0, 0.05) == 105.0


def test_section117_fixture_b_price_quantiles() -> None:
    r = forecast_price_range(100.0, -0.03, 0.02, 0.06)
    assert r["valid"] is True
    assert r["q10_price"] == 97.0
    assert r["q50_price"] == 102.0
    assert r["q90_price"] == 106.0


def test_section117_fixture_c_positive_expectancy() -> None:
    assert calc_expected_net_r(0.60, 1.8, 0.40, -1.0) == 0.68


def test_section117_fixture_d_high_wr_negative_expectancy() -> None:
    assert calc_expected_net_r(0.70, 0.3, 0.30, -1.0) == -0.09


def test_section117_fixture_e_candidate_expected_r_with_fill_prob() -> None:
    assert calc_candidate_expected_r(0.50, 0.40, 0.0) == 0.20


def test_section117_fixture_f_delayed_outcome_availability() -> None:
    # Prediction at 10:00 (0), finalized at 14:00 (14_400_000)
    assert is_outcome_available_for_learning(14_400_000, 10_000_000) is False
    assert is_outcome_available_for_learning(14_400_000, 14_400_000) is True


def test_section117_fixture_g_unavailable_calibration() -> None:
    assert sanitize_calibrated_probability(0.82, calibration_valid=False) is None
    assert sanitize_calibrated_probability(0.61, calibration_valid=True) == 0.61


def test_section117_fixture_h_quantile_crossing_detected_and_repaired() -> None:
    bad = forecast_price_range(100.0, 0.05, 0.02, -0.01, allow_isotonic_sort_repair=False)
    assert bad["valid"] is False
    assert bad["reason"] == "INVALID_QUANTILE_ORDERING"

    repaired = forecast_price_range(100.0, 0.05, 0.02, -0.01, allow_isotonic_sort_repair=True)
    assert repaired["valid"] is True
    assert repaired["repaired_crossing"] is True
    assert repaired["q10_price"] == 99.0
    assert repaired["q90_price"] == 105.0


def test_disagreement_resolver_and_moti_and_70_reports() -> None:
    assert resolve_model_disagreement(["LONG", "SHORT", "WAIT"]) == "WAIT"
    assert resolve_model_disagreement(["LONG", "LONG", "SHORT"]) == "WAIT"  # 66.7% < 67%
    assert resolve_model_disagreement(["LONG", "LONG", "LONG", "SHORT"]) == "LONG"

    msg = format_moti_phase48_summary({
        "models_evaluated": 5,
        "horizons": "4h/24h/72h",
        "best_auc": 0.54,
        "q10_q90_coverage_pct": 78.5,
    })
    assert msg.startswith("Hi Vishesh!")
    assert "live trading remains disabled" in msg.lower()

    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_48_*.md"))
    assert len(reports) >= 70, f"Expected >= 70 Phase 48 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"

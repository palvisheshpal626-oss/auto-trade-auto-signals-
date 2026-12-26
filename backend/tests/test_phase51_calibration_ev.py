"""Phase 51: Probability Calibration & Expected Value Intelligence tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from app.core.phase48_multi_horizon_ai import calc_candidate_expected_r
from app.core.phase51_calibration_ev import (
    SAFETY_LOCK,
    calc_binary_ev_r,
    calc_breakeven_prob,
    calc_brier_skill_score,
    calc_brier_score,
    calc_ece,
    calc_log_loss,
    check_calibrator_compatibility,
    format_moti_phase51_summary,
    qualify_ev_decision,
    validate_probability_coherence,
)


def test_phase51_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section96_fixture_a_brier_and_bss() -> None:
    p = np.array([0.8, 0.8, 0.2, 0.2])
    y = np.array([1, 0, 0, 1])
    br = calc_brier_score(p, y)
    ref_br = calc_brier_score(np.array([0.5, 0.5, 0.5, 0.5]), y)
    assert br == 0.34
    assert ref_br == 0.25
    assert calc_brier_skill_score(br, ref_br) == -0.36
    assert calc_brier_skill_score(0.2, 0.0) is None


def test_section96_fixture_b_calibration_gap() -> None:
    p = np.full(100, 0.80)
    y = np.array([1] * 45 + [0] * 55)
    assert abs(calc_ece(p, y, n_bins=10) - 0.35) < 1e-5
    assert calc_log_loss(p, y) > 0.5


def test_section96_fixtures_c_d_e_compatibility() -> None:
    ok_c, reason_c = check_calibrator_compatibility(None, "m1", "24h")
    assert ok_c is False and reason_c == "CALIBRATION_UNAVAILABLE"

    meta = {"model_version": "m1", "prediction_horizon": "24h"}
    ok_d, reason_d = check_calibrator_compatibility(meta, "m2", "24h")
    assert ok_d is False and reason_d == "INCOMPATIBLE_MODEL_VERSION"

    ok_e, reason_e = check_calibrator_compatibility(meta, "m1", "4h")
    assert ok_e is False and reason_e == "INCOMPATIBLE_PREDICTION_HORIZON"


def test_section97_fixtures_a_b_c_d_ev_and_breakeven() -> None:
    assert calc_binary_ev_r(0.60, 1.80, 0.40, 1.00) == 0.68
    assert abs(calc_breakeven_prob(1.80, 1.00) - 0.357143) < 1e-5
    assert calc_binary_ev_r(0.80, 0.20, 0.20, 1.00) == -0.04
    assert calc_binary_ev_r(0.40, 2.00, 0.60, 1.00) == 0.20
    assert calc_candidate_expected_r(0.50, 0.40, 0.0) == 0.20


def test_section97_fixtures_e_f_g_h_coherence_and_gates() -> None:
    assert validate_probability_coherence(0.60, 0.50, 0.10) is False
    assert validate_probability_coherence(0.60, 0.35, 0.05) is True

    f = qualify_ev_decision(expected_net_r=0.30, strategy_validated=False, net_reward_risk=2.0, personal_capital_ok=True)
    assert f["decision"] == "WAIT" and "NO_VALIDATED_STRATEGY" in f["rejection_reasons"]

    g = qualify_ev_decision(expected_net_r=0.30, strategy_validated=True, net_reward_risk=1.5, personal_capital_ok=True)
    assert g["decision"] == "WAIT" and "INSUFFICIENT_REWARD_RISK" in g["rejection_reasons"]

    h = qualify_ev_decision(expected_net_r=0.30, strategy_validated=True, net_reward_risk=2.0, personal_capital_ok=False)
    assert h["decision"] == "WAIT" and "PERSONAL_CAPITAL_INSUFFICIENT" in h["rejection_reasons"]


def test_moti_summary_and_all_53_reports() -> None:
    msg = format_moti_phase51_summary({"short_platt_bss": -0.002, "short_iso_bss": -0.005, "calibration_status": "CALIBRATION_UNAVAILABLE"})
    assert msg.startswith("Hi Vishesh!")
    assert "CALIBRATION_UNAVAILABLE" in msg
    assert "live trading remains disabled" in msg.lower()

    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_51_*.md"))
    assert len(reports) >= 53, f"Expected >= 53 Phase 51 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"

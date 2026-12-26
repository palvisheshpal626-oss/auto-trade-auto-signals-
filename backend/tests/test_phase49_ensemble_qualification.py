"""Phase 49: Advanced AI Ensemble, Meta-Labeling & Master Signal Qualification tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from app.core.phase42_data_platform import count_independent_event_clusters
from app.core.phase49_ensemble_qualification import (
    SAFETY_LOCK,
    calc_expectancy_r,
    count_independent_evidence_groups,
    evaluate_manual_signal_readiness,
    evaluate_veto_metrics,
    format_moti_phase49_summary,
    qualify_master_signal,
)


def test_phase49_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section111_fixture_a_veto_metrics() -> None:
    v = evaluate_veto_metrics(baseline_winners=45, baseline_losers=55, rejected_winners=10, rejected_losers=35)
    assert v["retained_winners"] == 35
    assert v["retained_losers"] == 20
    assert v["retained_total"] == 55
    assert abs(v["retained_win_rate"] - 35 / 55) < 1e-5
    assert abs(v["winner_retention"] - 35 / 45) < 1e-5
    assert abs(v["loss_rejection_recall"] - 35 / 55) < 1e-5
    assert v["opportunity_coverage"] == 0.55


def test_section111_fixture_b_positive_expectancy() -> None:
    assert calc_expectancy_r(0.60, 1.8, 1.0) == 0.68


def test_section111_fixture_c_high_wr_negative_expectancy() -> None:
    assert calc_expectancy_r(0.80, 0.2, 1.0) == -0.04


def test_section111_fixture_d_uncalibrated_score_returns_none() -> None:
    s = qualify_master_signal(
        "BTCUSDT", "BULLISH", "LONG",
        strategy_validated=True, model_eligible=True,
        calibration_valid=False, raw_model_score=0.85,
        expected_net_r=0.3, reward_risk=2.0, m18_risk_approved=True, manual_signal_ready=True,
    )
    assert s["calibrated_probability"] is None
    assert s["final_signal"] == "WAIT"
    assert "CALIBRATION_UNAVAILABLE" in s["rejection_reasons"]


def test_section111_fixture_e_direction_preserved_on_wait() -> None:
    s = qualify_master_signal(
        "ETHUSDT", "BULLISH", "LONG",
        strategy_validated=True, model_eligible=True,
        calibration_valid=True, raw_model_score=0.55,
        expected_net_r=-0.10, reward_risk=2.0, m18_risk_approved=True, manual_signal_ready=True,
    )
    assert s["directional_bias"] == "BULLISH"
    assert s["candidate_direction"] == "LONG"
    assert s["economic_qualification"] == "REJECTED"
    assert s["final_signal"] == "WAIT"


def test_section111_fixture_f_duplicate_evidence_groups() -> None:
    clones = [{"model_id": f"m{i}", "source_group": "RSI_PRICE"} for i in range(10)]
    assert count_independent_evidence_groups(clones) == 1


def test_section111_fixture_g_m18_risk_failure_blocks() -> None:
    s = qualify_master_signal(
        "SOLUSDT", "BULLISH", "LONG",
        strategy_validated=True, model_eligible=True,
        calibration_valid=True, raw_model_score=0.70,
        expected_net_r=0.50, reward_risk=2.2, m18_risk_approved=False, manual_signal_ready=True,
    )
    assert s["risk_qualification"] == "REJECTED"
    assert s["final_signal"] == "WAIT"
    assert "RISK_LIMIT_EXCEEDED" in s["rejection_reasons"]


def test_section111_fixture_h_three_correlated_signals() -> None:
    ts = np.array([1000, 2000, 3000])
    assert count_independent_event_clusters(ts, cluster_gap_ms=4 * 3600 * 1000) == 1


def test_section111_fixtures_i_and_j_readiness_gate() -> None:
    r = evaluate_manual_signal_readiness(
        strategy_validated=False, calibration_valid=False,
        prospective_independent_n=0, independent_review_approved=False, legal_review_completed=False,
    )
    assert r["status"] == "MANUAL_SIGNAL_NOT_READY"
    assert r["approved_manual_signals_allowed"] is False


def test_moti_summary_and_all_56_reports() -> None:
    msg = format_moti_phase49_summary({"stacking_auc_short": 0.54, "manual_readiness_status": "MANUAL_SIGNAL_NOT_READY"})
    assert msg.startswith("Hi Vishesh!")
    assert "MANUAL_SIGNAL_NOT_READY" in msg
    assert "live trading remains disabled" in msg.lower()

    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_49_*.md"))
    assert len(reports) >= 56, f"Expected >= 56 Phase 49 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"

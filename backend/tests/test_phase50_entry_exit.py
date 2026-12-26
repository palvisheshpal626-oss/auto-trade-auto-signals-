"""Phase 50: High-Precision Entry, Exit, Stop-Loss & Take-Profit tests."""

from __future__ import annotations

from pathlib import Path

from app.core.phase43_learning_repair import classify_forensic_record, settle_linear_trade
from app.core.phase49_ensemble_qualification import qualify_master_signal
from app.core.phase50_entry_exit import (
    SAFETY_LOCK,
    allocate_tp_quantities,
    check_entry_overextension,
    compare_fill_policy,
    evaluate_net_rr_geometry,
    format_moti_phase50_summary,
    update_trailing_stop,
    validate_stop_modification,
)


def test_phase50_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section106_fixture_a_net_rr_accepted() -> None:
    r = evaluate_net_rr_geometry("LONG", entry_price=100, stop_loss=98, target_price=104, quantity=10, total_round_trip_cost=1)
    assert r["accepted"] is True
    assert r["planned_net_reward"] == "39.0000"
    assert r["planned_economic_loss"] == "21.0000"
    assert abs(r["net_rr"] - 39 / 21) < 1e-5


def test_section106_fixture_b_net_rr_rejected() -> None:
    r = evaluate_net_rr_geometry("LONG", entry_price=100, stop_loss=98, target_price=104, quantity=10, total_round_trip_cost=3)
    assert r["accepted"] is False
    assert r["reason"] == "INSUFFICIENT_REWARD_RISK"
    assert r["planned_net_reward"] == "37.0000"
    assert r["planned_economic_loss"] == "23.0000"
    assert abs(r["net_rr"] - 37 / 23) < 1e-5


def test_section106_fixtures_c_and_d_stop_widening_blocked() -> None:
    c = validate_stop_modification("LONG", original_stop=98.0, proposed_stop=97.0)
    assert c["allowed"] is False
    d = validate_stop_modification("SHORT", original_stop=102.0, proposed_stop=103.0)
    assert d["allowed"] is False
    # Protective moves allowed + monotonic trailing
    assert update_trailing_stop("LONG", 98.0, 99.5) == 99.5
    assert update_trailing_stop("LONG", 99.5, 98.0) == 99.5
    assert update_trailing_stop("SHORT", 102.0, 100.5) == 100.5
    assert update_trailing_stop("SHORT", 100.5, 103.0) == 100.5


def test_section106_fixture_e_expired_limit_not_loss() -> None:
    out, elig, _, _, _ = classify_forensic_record("MISSED_SL_LOSS", -1.0, 1.1, 0.4)
    assert out == "NOT_TRIGGERED"
    assert elig == "EXPIRED_UNTRIGGERED"


def test_section106_fixture_f_same_price_net_loss_with_costs() -> None:
    r = settle_linear_trade("LONG", entry_price=100, exit_price=100, quantity=1, total_costs=2)
    assert r["net_pnl"] == "-2.0000"
    assert r["outcome"] == "LOSS"


def test_section106_fixture_g_partial_tp_allocations() -> None:
    assert allocate_tp_quantities(10, [0.5, 0.3, 0.2], qty_step="1") == ["5", "3", "2"]


def test_section106_fixture_h_ambiguous_intrabar() -> None:
    out, elig, _, _, _ = classify_forensic_record("UNKNOWN_INTRABAR", None, None, None)
    assert out == "AMBIGUOUS"
    assert elig == "AMBIGUOUS_PRICE_PATH"


def test_section106_fixture_i_anti_chase_overextended() -> None:
    r = check_entry_overextension("LONG", zone_low=100.0, zone_high=101.0, current_price=105.0, atr=1.0, max_atr_chase=1.0)
    assert r["status"] == "ENTRY_OVEREXTENDED"
    assert r["action"] == "WAIT_FOR_PULLBACK"


def test_section106_fixture_j_unvalidated_strategy_wait() -> None:
    s = qualify_master_signal(
        "BTCUSDT", "BULLISH", "LONG",
        strategy_validated=False, model_eligible=True,
        calibration_valid=True, raw_model_score=0.65,
        expected_net_r=0.35, reward_risk=2.1, m18_risk_approved=True, manual_signal_ready=True,
    )
    assert s["final_signal"] == "WAIT"
    assert "NO_VALIDATED_STRATEGY" in s["rejection_reasons"]


def test_section106_fixture_k_fill_rate_vs_per_candidate_expectancy() -> None:
    pa = compare_fill_policy(filled_n=80, total_candidates=100, conditional_expectancy_r=0.20)
    pb = compare_fill_policy(filled_n=20, total_candidates=100, conditional_expectancy_r=0.40)
    assert pa["per_candidate_expectancy_r"] == 0.16
    assert pb["per_candidate_expectancy_r"] == 0.08
    assert pa["per_candidate_expectancy_r"] > pb["per_candidate_expectancy_r"]


def test_moti_summary_and_all_51_reports() -> None:
    msg = format_moti_phase50_summary({"mae_q90_coverage_pct": 89.2, "mfe_q90_coverage_pct": 90.1, "pullback_fill_rate_pct": 72.0})
    assert msg.startswith("Hi Vishesh!")
    assert "1.80" in msg
    assert "live trading remains disabled" in msg.lower()

    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_50_*.md"))
    assert len(reports) >= 51, f"Expected >= 51 Phase 50 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"

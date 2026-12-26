"""Phase 54: Personal Capital-Aware Trading Intelligence & 30-Gate Certification tests."""

from __future__ import annotations

from pathlib import Path

from app.core.phase43_learning_repair import classify_forensic_record
from app.core.phase54_personal_certification import (
    SAFETY_LOCK,
    calc_effective_risk_budget,
    certify_manual_signal_30_gates,
    format_moti_phase54_summary,
    handle_moti_personal_request,
    reserve_risk_budget,
    revalidate_certificate,
    size_personal_position,
)


def test_phase54_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section95_fixture_a_effective_risk_budget() -> None:
    r = calc_effective_risk_budget(100.0, 1.0, 2.0, 0.50, 5.0, 5.0)
    assert r["preliminary_risk_usdt"] == 1.0
    assert r["effective_risk_usdt"] == 0.50


def test_section95_fixture_b_sizing_with_adverse_cost() -> None:
    r = size_personal_position(
        entry_price=100, stop_loss=98, permitted_risk_usdt="1.00",
        qty_step="0.05", min_notional_usdt="5.0", adverse_cost_usdt="0.10",
    )
    # (1.00 - 0.10) / 2.0 = 0.45 qty -> total risk = 0.45*2 + 0.10 = 1.00
    assert r["feasible"] is True
    assert r["quantity"] == "0.45"
    assert r["total_risk_usdt"] == "1.0000"


def test_section95_fixtures_c_d_e_f_certification_gates() -> None:
    c = certify_manual_signal_30_gates("BTCUSDT", "LONG", {}, min_rr_ok=False, calibration_ok=False, prospective_ok=False, expected_net_r=-0.1)
    assert c["status"] == "MANUAL_SIGNAL_NOT_READY"
    assert c["final_signal"] == "WAIT"
    assert "G13_probability_calibration" in c["failed_gates"]
    assert "G09_independent_expectancy" in c["failed_gates"]
    assert "G19_net_reward_risk" in c["failed_gates"]
    assert "G11_prospective_evidence" in c["failed_gates"]

    # Fixture F: All pass except prospective validation -> NOT certified
    f = certify_manual_signal_30_gates("BTCUSDT", "LONG", {}, min_rr_ok=True, calibration_ok=True, prospective_ok=False, expected_net_r=0.4)
    assert f["status"] == "MANUAL_SIGNAL_NOT_READY"
    assert f["final_signal"] == "WAIT"


def test_section95_fixture_g_stale_data_revokes_certificate() -> None:
    rev = revalidate_certificate("MANUAL_SIGNAL_CERTIFIED", data_is_stale=True, daily_lock_active=False)
    assert rev["status"] == "CERTIFICATION_REVOKED"
    assert rev["final_signal"] == "WAIT"


def test_section95_fixture_h_no_double_reservation() -> None:
    r1 = reserve_risk_budget(1.0, 1.0)
    assert r1["reserved"] is True and r1["remaining_after"] == 0.0
    r2 = reserve_risk_budget(r1["remaining_after"], 1.0)
    assert r2["reserved"] is False and r2["reason"] == "PORTFOLIO_RISK_EXCEEDED"


def test_section95_fixtures_i_j_k_l() -> None:
    i_req = handle_moti_personal_request("UPDATE_CAPITAL", confirmed=False)
    assert i_req["allowed"] is False and i_req["status"] == "CONFIRMATION_REQUIRED"

    j_req = handle_moti_personal_request("EXECUTE_REAL_ORDER", confirmed=True)
    assert j_req["allowed"] is False and j_req["status"] == "EXECUTION_UNAUTHORIZED"

    k_rb = calc_effective_risk_budget(100.0, 1.0, 2.0, 3.0, 6.0, 5.0, daily_loss_lock_active=True)
    assert k_rb["new_certified_entries_allowed"] is False and k_rb["effective_risk_usdt"] == 0.0

    l_out, _, _, _, _ = classify_forensic_record("MISSED_SL_LOSS", -1.0, 1.2, 0.3)
    assert l_out == "NOT_TRIGGERED"


def test_moti_summary_and_all_53_reports() -> None:
    msg = format_moti_phase54_summary({"capital_scenarios_tested": 6, "feasible_btc_scenarios": 2, "readiness_status": "MANUAL_SIGNAL_NOT_READY"})
    assert msg.startswith("Hi Vishesh!")
    assert "MANUAL_SIGNAL_NOT_READY" in msg
    assert "live trading remains disabled" in msg.lower()

    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_54_*.md"))
    assert len(reports) >= 53, f"Expected >= 53 Phase 54 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"

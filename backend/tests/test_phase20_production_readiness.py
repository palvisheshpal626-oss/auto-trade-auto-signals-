"""Deterministic unit tests for Phase 20 Production Readiness & Interlock Engine."""

from __future__ import annotations

import sqlite3

from app.crypto_futures.production_readiness import (
    READINESS_VERSION,
    SAFETY_LOCK,
    build_moti_final_readiness_summary,
    check_preorder_interlock,
    ensure_readiness_schema,
    evaluate_live_activation_interlock,
    is_gate_expired,
    persist_readiness_snapshot,
)


def test_safety_lock_and_fail_closed_interlock() -> None:
    assert READINESS_VERSION == "cf-production-readiness-v20.0.0"
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["min_reward_risk"] == 1.80

    # 24/25 PASS (96%) with 1 mandatory FAIL MUST return NOT_READY_FOR_LIVE
    gates = [
        {"gate_id": f"G{i:02d}", "mandatory": True, "verification_status": "PASS"}
        for i in range(1, 25)
    ] + [{"gate_id": "G25", "mandatory": True, "verification_status": "FAIL"}]
    res = evaluate_live_activation_interlock(gates, live_trading_enabled=True, real_trading_authorized=True)
    assert res["completion_pct"] == 96.0
    assert res["live_allowed"] is False
    assert res["final_verdict"] == "NOT_READY_FOR_LIVE"
    assert res["blocking_mandatory_gates"] == ["G25:FAIL"]

    # Expired evidence MUST block activation
    assert is_gate_expired("2020-01-01T00:00:00+00:00", now_utc="2026-12-25T05:00:00+00:00") is True
    exp_gates = [{"gate_id": "G01", "mandatory": True, "verification_status": "PASS", "expiration_timestamp": "2020-01-01T00:00:00+00:00"}]
    res_exp = evaluate_live_activation_interlock(exp_gates, live_trading_enabled=True, real_trading_authorized=True, now_utc="2026-12-25T05:00:00+00:00")
    assert res_exp["live_allowed"] is False
    assert res_exp["counts"]["EXPIRED"] == 1

    # Hard blocks always apply even if all gates PASS
    all_pass = [{"gate_id": "G01", "mandatory": True, "verification_status": "PASS"}]
    res_hard = evaluate_live_activation_interlock(all_pass, live_trading_enabled=False, real_trading_authorized=False, kill_switch_active=True, account_mismatch=True, unknown_orders_count=2)
    assert res_hard["live_allowed"] is False
    assert "LIVE_TRADING_DISABLED" in res_hard["hard_blocks"]
    assert "KILL_SWITCH_ACTIVE" in res_hard["hard_blocks"]
    assert "ACCOUNT_MISMATCH" in res_hard["hard_blocks"]
    assert "UNKNOWN_ORDERS_2" in res_hard["hard_blocks"]


def test_preorder_interlock_certificate_persistence_and_moti() -> None:
    pre_bad = check_preorder_interlock(
        readiness_verdict="NOT_READY_FOR_LIVE",
        account_matched=False,
        environment="BINANCE_LIVE",
        data_fresh=False,
        calibrated=False,
        expected_net_r=-0.05,
        reward_to_risk=1.2,
        m18_approved=False,
        kill_switch_active=True,
    )
    assert pre_bad["allowed"] is False
    assert "NOT_READY_FOR_LIVE" in pre_bad["reasons"]
    assert "ACCOUNT_MISMATCH" in pre_bad["reasons"]
    assert "STALE_MARKET_DATA" in pre_bad["reasons"]
    assert "CALIBRATION_UNAVAILABLE" in pre_bad["reasons"]
    assert "M18_RISK_REJECTED" in pre_bad["reasons"]
    assert "KILL_SWITCH_ACTIVE" in pre_bad["reasons"]

    conn = sqlite3.connect(":memory:")
    ensure_readiness_schema(conn)
    cert = persist_readiness_snapshot(
        conn,
        gates=[
            {"gate_id": "G01", "gate_name": "Data", "gate_category": "DATA", "verification_status": "PASS", "evidence_reference": "test"},
            {"gate_id": "G04", "gate_name": "Strategy", "gate_category": "ECON", "verification_status": "FAIL", "evidence_reference": "test", "failure_reason": "NO_EDGE"},
        ],
        source_commit="deadbeef",
        configuration_hash="hash123",
    )
    assert cert["interlock"]["final_verdict"] == "NOT_READY_FOR_LIVE"
    assert cert["interlock"]["live_allowed"] is False
    assert conn.execute("SELECT COUNT(*) FROM cf_readiness_gates").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM cf_readiness_certificates").fetchone()[0] == 1
    conn.close()

    moti = build_moti_final_readiness_summary(cert["interlock"])
    assert moti.startswith("Hi Vishesh!")
    assert "NOT_READY_FOR_LIVE" in moti
    assert "Real trading remains disabled" in moti

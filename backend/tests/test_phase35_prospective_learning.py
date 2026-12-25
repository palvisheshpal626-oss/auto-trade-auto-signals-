"""Deterministic Phase 35 tests: immutability, delayed/exactly-once learning, PSI, health, governance, MOTI."""

from __future__ import annotations

import sqlite3

import numpy as np

from app.core.prospective_learning_engine import (
    PROSPECTIVE_LEARNING_VERSION,
    SAFETY_LOCK,
    classify_loss_event,
    classify_psi_drift,
    classify_strategy_health,
    compute_psi,
    enqueue_learning_event,
    evaluate_promotion_eligibility,
    format_moti_learning_summary,
    process_eligible_learning_events,
    record_immutable_prediction,
)


def test_immutable_prediction_and_exactly_once_delayed_learning():
    conn = sqlite3.connect(":memory:")
    r1 = record_immutable_prediction(
        conn, "pred-1", "camp-1", "BTCUSDT", "H1", "SHORT", "EMA_TREND_SHORT", "v1", "m1",
        {"rsi": 0.4}, 1000, "cfg-abc",
    )
    r2 = record_immutable_prediction(
        conn, "pred-1", "camp-1", "BTCUSDT", "H1", "LONG", "EMA_TREND_LONG", "v1", "m1",
        {"rsi": -0.4}, 1000, "cfg-xyz",
    )
    assert r1["status"] == "RECORDED"
    assert r2["status"] == "IMMUTABLE_ALREADY_EXISTS"

    # Future-dated outcome stays LEARNING_PENDING and is NOT processed early
    e_future = enqueue_learning_event(conn, "out-1", "river_long", "v35", "f32", outcome_available_ms=5000, now_ms=2000)
    assert e_future["status"] == "LEARNING_PENDING"
    p_early = process_eligible_learning_events(conn, now_ms=2000)
    assert p_early["processed_count"] == 0

    # Duplicate event is blocked
    e_dup = enqueue_learning_event(conn, "out-1", "river_long", "v35", "f32", outcome_available_ms=5000, now_ms=6000)
    assert e_dup["status"] == "DUPLICATE_BLOCKED"

    # Once time passes outcome_available_ms, it processes exactly once
    p_ok = process_eligible_learning_events(conn, now_ms=6000)
    assert p_ok["processed_count"] == 1
    p_again = process_eligible_learning_events(conn, now_ms=7000)
    assert p_again["processed_count"] == 0
    conn.close()


def test_psi_loss_health_promotion_and_moti():
    rng = np.random.default_rng(7)
    ref = rng.normal(0.0, 1.0, 500)
    same = rng.normal(0.0, 1.0, 500)
    shifted = rng.normal(2.0, 1.0, 500)
    psi_same = compute_psi(ref, same)
    psi_shift = compute_psi(ref, shifted)
    assert classify_psi_drift(psi_same) == "STABLE"
    assert classify_psi_drift(psi_shift) == "SIGNIFICANT_DRIFT"
    assert classify_psi_drift(compute_psi(ref[:10], same[:10])) == "DATA_INSUFFICIENT"

    assert classify_loss_event(-1.0)["category"] == "NORMAL_STRATEGY_LOSS"
    assert classify_loss_event(-1.0, execution_slippage_bps=30.0)["category"] == "EXECUTION_RELATED_LOSS"
    assert classify_loss_event(-1.0, risk_violation=True)["category"] == "RISK_POLICY_VIOLATION"
    assert classify_loss_event(0.5)["category"] == "NOT_A_LOSS"

    assert classify_strategy_health(10, -0.5, 0.5, 5.0) == "MONITORING"
    assert classify_strategy_health(100, -0.2, 0.8, 12.0) == "DEGRADED"
    assert classify_strategy_health(100, -0.02, 0.98, 10.0) == "WARNING"
    assert classify_strategy_health(100, 0.12, 1.3, 8.0) == "HEALTHY"

    prom_no = evaluate_promotion_eligibility(False, 20, -0.1, False)
    assert prom_no["eligible_for_promotion"] is False
    assert prom_no["auto_promotion_applied"] is False

    prom_yes = evaluate_promotion_eligibility(True, 120, 0.03, True)
    assert prom_yes["eligible_for_promotion"] is True
    assert prom_yes["auto_promotion_applied"] is False

    msg = format_moti_learning_summary({"expired_unlearned_count": 190, "river_long_auc": 0.4814, "river_short_auc": 0.4903, "improvement_status": "NO_VERIFIED_IMPROVEMENT"})
    assert msg.startswith("Hi Vishesh!")
    assert "disabled" in msg.lower()
    assert PROSPECTIVE_LEARNING_VERSION.startswith("cf-prospective-learning-v35")
    assert SAFETY_LOCK["live_trading_enabled"] is False

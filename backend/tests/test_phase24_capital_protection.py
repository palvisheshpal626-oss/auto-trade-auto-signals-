"""Deterministic unit tests for Phase 24 Capital Protection & AI Loss Prediction."""

from __future__ import annotations

import sqlite3

from app.core.capital_protection_engine import (
    PROTECTION_VERSION,
    SAFETY_LOCK,
    activate_kill_switch,
    adjust_equity_for_cashflows,
    assess_market_stress,
    build_moti_protection_summary,
    check_liquidation_safety,
    classify_strategy_health,
    compute_drawdown_tier,
    count_consecutive_losses,
    ensure_protection_schema,
    evaluate_protection_state,
    get_kill_switch_state,
    persist_lock,
    reset_daily_locks_preserve_higher,
)
from app.core.loss_prediction_engine import (
    LOSS_PREDICTION_VERSION,
    compute_loss_classifier_metrics,
    evaluate_trade_veto,
)


def test_safety_lock_cashflows_and_drawdown_tiers() -> None:
    assert PROTECTION_VERSION == "cf-capital-protection-v24.0.0"
    assert LOSS_PREDICTION_VERSION == "cf-loss-prediction-v24.0.0"
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["min_reward_risk"] == 1.80

    # Deposit excluded from trading profit
    dep = adjust_equity_for_cashflows(starting_equity=1000.0, current_equity=1500.0, deposits=500.0)
    assert dep["trading_pnl"] == 0.0
    # Withdrawal excluded from trading loss
    wd = adjust_equity_for_cashflows(starting_equity=1000.0, current_equity=700.0, withdrawals=300.0)
    assert wd["trading_pnl"] == 0.0

    assert compute_drawdown_tier(1.0)["state"] == "NORMAL"
    assert compute_drawdown_tier(5.0)["risk_multiplier"] == 0.50
    assert compute_drawdown_tier(8.0)["risk_multiplier"] == 0.25
    assert compute_drawdown_tier(15.0)["new_entries_allowed"] is False


def test_locks_persistence_daily_reset_and_kill_switch() -> None:
    conn = sqlite3.connect(":memory:")
    ensure_protection_schema(conn)
    persist_lock(conn, account_id="acc1", lock_state="DAILY_LOSS_LOCK", period_scope="DAILY", trigger_reason="Daily hit")
    persist_lock(conn, account_id="acc1", lock_state="WEEKLY_LOSS_LOCK", period_scope="WEEKLY", trigger_reason="Weekly hit")
    cleared = reset_daily_locks_preserve_higher(conn, "acc1")
    assert cleared == 1
    remaining = [r[0] for r in conn.execute("SELECT lock_state FROM cf_protection_locks WHERE active=1").fetchall()]
    assert remaining == ["WEEKLY_LOSS_LOCK"]

    activate_kill_switch(conn, "Emergency test")
    ks = get_kill_switch_state(conn)
    assert ks["active"] is True
    st = evaluate_protection_state(active_states=["DAILY_LOSS_LOCK"], kill_switch_active=ks["active"])
    assert st["prevailing_state"] == "EMERGENCY_STOP"
    assert st["new_entries_allowed"] is False
    assert st["protective_monitoring_active"] is True
    conn.close()


def test_streaks_stress_liquidation_veto_and_moti() -> None:
    assert count_consecutive_losses(["WIN_TP2", "LOSS_SL", "EXPIRED", "BREAKEVEN", "LOSS_SL", "UNTRIGGERED"]) == 2
    assert assess_market_stress(data_stale=True)["state"] == "DATA_UNAVAILABLE"
    assert assess_market_stress(realized_vol_ratio=4.5)["state"] == "MARKET_STRESS_LOCK"

    assert check_liquidation_safety(direction="LONG", entry_price=100.0, stop_loss=95.0, liquidation_price=None)["safe"] is False
    assert check_liquidation_safety(direction="LONG", entry_price=100.0, stop_loss=95.0, liquidation_price=96.0)["safe"] is False
    assert check_liquidation_safety(direction="LONG", entry_price=100.0, stop_loss=95.0, liquidation_price=85.0)["safe"] is True

    # Veto keeps analytical direction intact
    v = evaluate_trade_veto(
        direction="BUY", validated_loss_probability=0.72, expected_net_return=-0.1,
        protection_new_entries_allowed=False, model_validated=True,
    )
    assert v["direction"] == "BUY"
    assert v["qualification"] == "REJECTED"
    assert "CAPITAL_PROTECTION_ACTIVE" in v["reasons"]
    assert "HIGH_VALIDATED_LOSS_PROBABILITY" in v["reasons"]
    assert v["execution_allowed"] is False

    m = compute_loss_classifier_metrics([1, 0, 1, 0, 1, 1, 0, 1, 0, 1], [0.8, 0.2, 0.7, 0.3, 0.9, 0.4, 0.1, 0.8, 0.2, 0.7], [-1.0, 2.0, -1.0, 2.0, -1.0, -1.0, 2.0, -1.0, 2.0, -1.0], veto_threshold=0.6)
    assert m["status"] == "COMPLETED"
    assert m["true_losses_prevented"] > 0

    assert classify_strategy_health(resolved_trades=10, expectancy_r=-0.5, profit_factor=0.5, cost_2x_expectancy_r=-1.0) == "ACTIVE_RESEARCH"
    assert classify_strategy_health(resolved_trades=50, expectancy_r=-0.1, profit_factor=0.8, cost_2x_expectancy_r=-0.2) == "SUSPENDED"

    moti = build_moti_protection_summary(prevailing_state="NORMAL", kill_switch_active=False, drawdown_pct=0.0, consecutive_losses=1, resolved_trades=198, win_rate_pct=46.97)
    assert moti.startswith("Hi Vishesh!")
    assert "46.97%" in moti
    assert "disabled" in moti

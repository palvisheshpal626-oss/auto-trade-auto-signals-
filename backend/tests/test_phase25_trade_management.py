"""Deterministic unit tests for Phase 25 Trade Management & Dynamic Exit Engine."""

from __future__ import annotations

import sqlite3

from app.core.trade_management_engine import (
    SAFETY_LOCK,
    TRADE_MGMT_VERSION,
    build_moti_position_summary,
    compute_economic_breakeven_price,
    compute_excursions,
    compute_monotonic_trailing_stop,
    ensure_trade_mgmt_schema,
    evaluate_position_management,
    plan_partial_exit,
)


def test_safety_lock_excursions_and_breakeven() -> None:
    assert TRADE_MGMT_VERSION == "cf-trade-management-v25.0.0"
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["min_reward_risk"] == 1.80

    exc_l = compute_excursions(
        direction="LONG", entry_price=100.0, initial_sl=95.0,
        current_price=105.0, peak_favorable_price=110.0, worst_adverse_price=98.0,
    )
    assert exc_l["unrealized_r"] == 1.0
    assert exc_l["mfe_r"] == 2.0
    assert exc_l["mae_r"] == 0.4
    assert exc_l["giveback_pct"] == 50.0
    assert exc_l["capture_efficiency_pct"] == 50.0

    be_l = compute_economic_breakeven_price(direction="LONG", entry_price=100.0, remaining_qty=1.0, fee_bps_rt=10.0, slippage_bps_rt=4.0)
    assert be_l["economic_be_price"] > 100.0
    be_s = compute_economic_breakeven_price(direction="SHORT", entry_price=100.0, remaining_qty=1.0, fee_bps_rt=10.0, slippage_bps_rt=4.0)
    assert be_s["economic_be_price"] < 100.0


def test_monotonic_trailing_and_partial_exit_dust() -> None:
    # LONG stop never moves down
    t_up = compute_monotonic_trailing_stop(direction="LONG", entry_price=100.0, initial_sl=95.0, current_sl=98.0, current_price=110.0, atr=3.0, atr_mult=2.0, activation_r=1.0)
    assert t_up["updated"] is True and t_up["proposed_sl"] == 104.0
    t_hold = compute_monotonic_trailing_stop(direction="LONG", entry_price=100.0, initial_sl=95.0, current_sl=106.0, current_price=110.0, atr=3.0, atr_mult=2.0, activation_r=1.0)
    assert t_hold["updated"] is False and t_hold["proposed_sl"] == 106.0

    # SHORT stop never moves up
    ts = compute_monotonic_trailing_stop(direction="SHORT", entry_price=100.0, initial_sl=105.0, current_sl=96.0, current_price=90.0, atr=3.0, atr_mult=2.0, activation_r=1.0)
    assert ts["updated"] is False and ts["proposed_sl"] == 96.0

    # Partial exit dust rejection
    assert plan_partial_exit(remaining_qty=0.002, exit_pct=0.5, step_size=0.001, min_close_qty=0.001)["valid"] is True
    assert plan_partial_exit(remaining_qty=0.001, exit_pct=0.5, step_size=0.001, min_close_qty=0.001)["reason"] == "BELOW_MIN_CLOSE_QTY"


def test_evaluate_management_schema_and_moti() -> None:
    stale = evaluate_position_management(
        symbol="BTCUSDT", direction="LONG", timeframe="H1",
        entry_price=100.0, initial_sl=95.0, current_sl=95.0, current_price=102.0,
        peak_favorable_price=102.0, worst_adverse_price=99.0, holding_hours=2.0, atr=2.0, data_fresh=False,
    )
    assert stale["action"] == "WAIT_FOR_DATA" and stale["execution_allowed"] is False

    inv = evaluate_position_management(
        symbol="BTCUSDT", direction="LONG", timeframe="H1",
        entry_price=100.0, initial_sl=95.0, current_sl=95.0, current_price=102.0,
        peak_favorable_price=102.0, worst_adverse_price=99.0, holding_hours=2.0, atr=2.0, thesis_status="THESIS_INVALIDATED",
    )
    assert inv["action"] == "CLOSE_FULL" and inv["broker_modified"] is False

    gb = evaluate_position_management(
        symbol="BTCUSDT", direction="LONG", timeframe="H1",
        entry_price=100.0, initial_sl=95.0, current_sl=95.0, current_price=105.0,
        peak_favorable_price=110.0, worst_adverse_price=99.0, holding_hours=10.0, atr=2.0,
    )
    assert gb["action"] == "BOOK_PARTIAL_PROFIT" and gb["execution_allowed"] is False

    tm = evaluate_position_management(
        symbol="BTCUSDT", direction="LONG", timeframe="H1",
        entry_price=100.0, initial_sl=95.0, current_sl=95.0, current_price=101.0,
        peak_favorable_price=102.0, worst_adverse_price=99.0, holding_hours=50.0, atr=2.0,
    )
    assert tm["action"] == "TIME_EXIT"

    conn = sqlite3.connect(":memory:")
    ensure_trade_mgmt_schema(conn)
    assert conn.execute("SELECT COUNT(*) FROM cf_managed_positions").fetchone()[0] == 0
    conn.close()

    moti = build_moti_position_summary(gb)
    assert moti.startswith("Hi Vishesh!")
    assert "BOOK_PARTIAL_PROFIT" in moti
    assert "no broker position was modified" in moti

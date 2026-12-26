"""Tests for TradeReadinessMonitor state machine, persistence, dedup, manual positions & MOTI."""
from __future__ import annotations

from pathlib import Path

from app.core.moti_assistant_core import answer_moti_query
from app.crypto_futures.trade_readiness_monitor import (
    STATE_APPROACHING,
    STATE_READY,
    STATE_RESEARCH_READY,
    STATE_WAIT_RISK,
    STATE_WAIT_STALE,
    STATE_WAIT_STRATEGY,
    acknowledge_notification,
    close_manual_position,
    confirm_manual_position,
    evaluate_readiness_snapshot,
    list_manual_positions,
    list_monitored_markets,
    list_notifications,
    start_monitoring,
    stop_monitoring,
)


def test_readiness_state_machine_never_fabricates_ready():
    stale = evaluate_readiness_snapshot(
        symbol="BTCUSDT", direction="LONG", mark_price=87000, spread_bps=1.0,
        funding_bps_per_8h=1.0, analysis_age_sec=900, entry_price=87000,
        stop_loss=85000, take_profit_1=92000,
    )
    assert stale["readiness_state"] == STATE_WAIT_STALE
    assert stale["trade_now_enabled"] is False

    unval = evaluate_readiness_snapshot(
        symbol="SOLUSDT", direction="SHORT", mark_price=135.0, spread_bps=1.0,
        funding_bps_per_8h=1.0, analysis_age_sec=30, entry_price=135.0,
        stop_loss=139.0, take_profit_1=126.0, strategy_validated=False,
    )
    assert unval["readiness_state"] == STATE_WAIT_STRATEGY
    assert unval["trade_now_enabled"] is False

    bad_rr = evaluate_readiness_snapshot(
        symbol="XRPUSDT", direction="LONG", mark_price=2.0, spread_bps=2.0,
        funding_bps_per_8h=1.0, analysis_age_sec=20, entry_price=2.0,
        stop_loss=1.90, take_profit_1=2.12, strategy_validated=True,
    )
    assert bad_rr["readiness_state"] == STATE_WAIT_RISK
    assert bad_rr["trade_now_enabled"] is False

    # Even if entry reached and not certified, returns RESEARCH ENTRY READY or WAIT_PROB — never READY TO TRADE
    not_cert = evaluate_readiness_snapshot(
        symbol="ETHUSDT", direction="LONG", mark_price=1575.0, spread_bps=1.0,
        funding_bps_per_8h=1.0, analysis_age_sec=20, entry_price=1575.0,
        stop_loss=1540.0, take_profit_1=1660.0, strategy_validated=True,
        manual_certified=False,
    )
    assert not_cert["readiness_state"] != STATE_READY
    assert not_cert["is_research_only"] is True


def test_monitor_and_manual_position_lifecycle(tmp_path: Path):
    db = tmp_path / "test_readiness.db"

    res = start_monitoring(
        symbol="XRPUSDT", timeframe="H1", direction="SHORT",
        entry_price=2.10, stop_loss=2.163, take_profit_1=1.974, db_path=db,
    )
    assert res["ok"] is True
    mons = list_monitored_markets(db_path=db)
    assert len(mons) == 1 and mons[0]["symbol"] == "XRPUSDT"

    notifs = list_notifications(db_path=db)
    assert len(notifs) == 1
    assert notifs[0]["spoken_text"].startswith("Hi Vishesh!")
    assert acknowledge_notification(notifs[0]["event_id"], db_path=db)["updated"] is True

    # Confirm manual execution with idempotency
    c1 = confirm_manual_position(
        {"symbol": "XRPUSDT", "direction": "SHORT", "entry_price": 2.10, "quantity": 100.0, "leverage": 5, "idempotency_key": "k1"},
        db_path=db,
    )
    c2 = confirm_manual_position(
        {"symbol": "XRPUSDT", "direction": "SHORT", "entry_price": 2.10, "quantity": 100.0, "leverage": 5, "idempotency_key": "k1"},
        db_path=db,
    )
    assert c1["duplicate"] is False and c2["duplicate"] is True
    pid = c1["position"]["position_id"]
    assert c1["position"]["source"] == "MANUAL_USER_CONFIRMED"

    # Partial close 40, then full close 60
    p_close = close_manual_position(pid, exit_price=2.05, closed_qty=40.0, fees_usdt=0.10, db_path=db)
    assert p_close["action"] == "CONFIRM_PARTIAL_CLOSE"
    assert p_close["position"]["status"] == "OPEN"
    assert p_close["position"]["remaining_qty"] == 60.0

    f_close = close_manual_position(pid, exit_price=2.00, fees_usdt=0.15, db_path=db)
    assert f_close["action"] == "CONFIRM_FULL_CLOSE"
    assert f_close["position"]["status"] == "CLOSED"
    assert f_close["position"]["realized_net_pnl_usdt"] == round((2.10 - 2.05) * 40 - 0.10 + (2.10 - 2.00) * 60 - 0.15, 4)

    assert stop_monitoring("XRPUSDT", db_path=db)["stopped"] is True
    assert list_monitored_markets(db_path=db) == []


def test_moti_monitor_and_position_query():
    r1 = answer_moti_query("Which markets are you monitoring?")
    assert r1["response_text"].count("Hi Vishesh!") == 1
    r2 = answer_moti_query("How is my current position performing?")
    assert r2["response_text"].count("Hi Vishesh!") == 1

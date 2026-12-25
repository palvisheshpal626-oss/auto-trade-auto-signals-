"""Tests for Complete MT5 Live Account Synchronization (Incremental, Deduplication, Grouping, Disconnect/Recovery)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

from app.execution.account_sync import MT5AccountSyncEngine
from app.execution.phase_manager import TradingPhaseManager
from app.persistence.sqlite_store import SQLiteStore


def test_mt5_account_sync_dedup_grouping_disconnect_and_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "sync_test.db"
    sqlite = SQLiteStore(db_path=db_path)
    sqlite.initialize()

    now_ts = int(datetime.now(UTC).timestamp())
    mt5 = MagicMock()
    mt5.health_check.return_value = {"status": "connected", "connected": True, "login": 5060453829, "server": "MetaQuotes-Demo"}
    mt5.get_account_info.return_value = {
        "login": 5060453829,
        "server": "MetaQuotes-Demo",
        "currency": "USD",
        "balance": 96033.43,
        "equity": 96045.43,
        "margin": 120.0,
        "margin_free": 95925.43,
        "margin_level": 80037.86,
        "profit": 12.0,
        "leverage": 100,
        "trade_mode": "DEMO",
    }
    # 1 manual open position + 1 pending order
    mt5.positions_get.return_value = [
        {"ticket": 7001, "symbol": "EURUSD", "type": 0, "volume": 0.10, "price_open": 1.0650, "price_current": 1.0662, "sl": 1.0620, "tp": 1.0700, "profit": 12.0, "swap": 0.0, "commission": -0.70, "magic": 0, "comment": "manual", "time": now_ts - 600}
    ]
    mt5.orders_get.return_value = [
        {"ticket": 8001, "symbol": "XAUUSD", "type": 2, "volume_initial": 0.02, "volume_current": 0.02, "price_open": 3620.0, "sl": 3600.0, "tp": 3660.0, "state": 1, "time_setup": now_ts - 300}
    ]
    # 1 balance deposit + 1 position with entry + partial exit + final exit
    mt5.history_deals_get.return_value = [
        {"ticket": 10001, "order": 0, "position_id": 0, "symbol": "", "type": 2, "entry": 0, "volume": 0.0, "price": 0.0, "profit": 100000.0, "commission": 0.0, "swap": 0.0, "fee": 0.0, "magic": 0, "comment": "deposit", "time": now_ts - 86400},
        {"ticket": 10002, "order": 5001, "position_id": 9001, "symbol": "GBPUSD", "type": 0, "entry": 0, "volume": 0.20, "price": 1.2700, "profit": 0.0, "commission": -1.40, "swap": 0.0, "fee": 0.0, "magic": 0, "comment": "manual", "time": now_ts - 7200},
        {"ticket": 10003, "order": 5002, "position_id": 9001, "symbol": "GBPUSD", "type": 1, "entry": 1, "volume": 0.10, "price": 1.2750, "profit": 50.0, "commission": -0.70, "swap": 0.0, "fee": 0.0, "magic": 0, "comment": "partial", "time": now_ts - 3600},
        {"ticket": 10004, "order": 5003, "position_id": 9001, "symbol": "GBPUSD", "type": 1, "entry": 1, "volume": 0.10, "price": 1.2780, "profit": 80.0, "commission": -0.70, "swap": -0.20, "fee": 0.0, "magic": 0, "comment": "final", "time": now_ts - 1800},
    ]
    mt5.history_orders_get.return_value = [
        {"ticket": 5001, "position_id": 9001, "symbol": "GBPUSD", "type": 0, "volume_initial": 0.20, "volume_current": 0.0, "price_open": 1.2700, "sl": 1.2650, "tp": 1.2800, "state": 4, "time_setup": now_ts - 7200, "time_done": now_ts - 7200, "magic": 0, "comment": "manual"}
    ]

    # Initialize Cycle 13 first -> verify old history is NOT hidden by Cycle 13!
    TradingPhaseManager(sqlite).initialize_cycle_13()

    sync = MT5AccountSyncEngine(mt5_svc=mt5, sqlite_store=sqlite)
    r1 = sync.sync_once(force_full=True)
    assert r1["status"] == "SYNCED"
    assert r1["deals_fetched"] == 4
    assert r1["open_positions"] == 1
    assert r1["pending_orders"] == 1

    # Sync again -> deduplication prevents duplicate deals/orders
    r2 = sync.sync_once(force_full=True)
    assert r2["status"] == "SYNCED"
    snap = sync.get_snapshot()
    assert snap["sync_state"]["total_deals_synced"] == 4
    assert snap["sync_state"]["total_history_orders_synced"] == 1
    assert len(snap["views"]["open_positions"]) == 1
    assert len(snap["views"]["pending_orders"]) == 1

    # Grouped position #9001 combines entry + partial + final without duplicating P&L
    gp = snap["views"]["complete_account_history"]["grouped_positions"]
    assert len(gp) == 1
    assert gp[0]["position_id"] == 9001
    assert gp[0]["entry_volume"] == 0.20
    assert gp[0]["closed_volume"] == 0.20
    assert gp[0]["gross_profit"] == 130.0
    assert gp[0]["commission"] == -2.80
    assert gp[0]["swap"] == -0.20
    assert gp[0]["net_pnl"] == 127.0
    assert gp[0]["status"] == "CLOSED"

    # Balance deposit separated cleanly
    bops = snap["views"]["complete_account_history"]["balance_operations"]
    assert len(bops) == 1
    assert bops[0]["profit"] == 100000.0

    # Simulate MT5 disconnection
    mt5.health_check.return_value = {"status": "disconnected", "connected": False}
    mt5.get_account_info.return_value = None
    r_disc = sync.sync_once()
    assert r_disc["status"] == "DISCONNECTED"
    snap_disc = sync.get_snapshot()
    assert snap_disc["sync_state"]["status"] == "DISCONNECTED"

    # Reconnect + new deal -> recovers cleanly after restart
    mt5.health_check.return_value = {"status": "connected", "connected": True, "login": 5060453829, "server": "MetaQuotes-Demo"}
    mt5.get_account_info.return_value = {
        "login": 5060453829, "server": "MetaQuotes-Demo", "currency": "USD",
        "balance": 96100.0, "equity": 96100.0, "margin": 0.0, "margin_free": 96100.0,
        "margin_level": 0.0, "profit": 0.0, "leverage": 100, "trade_mode": "DEMO",
    }
    mt5.positions_get.return_value = []
    mt5.orders_get.return_value = []
    mt5.history_deals_get.return_value.append(
        {"ticket": 10005, "order": 5004, "position_id": 9002, "symbol": "EURUSD", "type": 0, "entry": 0, "volume": 0.05, "price": 1.0660, "profit": 0.0, "commission": -0.35, "swap": 0.0, "fee": 0.0, "magic": 0, "comment": "recovered", "time": now_ts - 60}
    )
    sqlite2 = SQLiteStore(db_path=db_path)
    sqlite2.initialize()
    sync2 = MT5AccountSyncEngine(mt5_svc=mt5, sqlite_store=sqlite2)
    sync2.sync_once(force_full=False)
    snap2 = sync2.get_snapshot()
    assert snap2["sync_state"]["status"] == "SYNCED"
    assert snap2["sync_state"]["total_deals_synced"] == 5
    assert len(snap2["views"]["open_positions"]) == 0

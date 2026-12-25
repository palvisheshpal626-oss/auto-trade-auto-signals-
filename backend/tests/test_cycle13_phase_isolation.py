"""Cycle 13 Acceptance Tests: Fresh DEMO Phase Isolation, Baseline, Strategy/Instrument Analytics & Restart Safety."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.execution.models import ExecutionMode, ExecutionOrderStatus, MT5ExecutionOrder, MT5TradeRecord
from app.execution.phase_manager import CYCLE_13_PHASE_ID, HISTORICAL_PHASE_ID, TradingPhaseManager
from app.persistence.sqlite_store import SQLiteStore


def _mock_services(sqlite: SQLiteStore) -> SimpleNamespace:
    mt5 = MagicMock()
    mt5.get_account_info.return_value = {
        "login": 5060453829,
        "server": "MetaQuotes-Demo",
        "trade_mode": 0,
        "currency": "USD",
        "balance": 96033.43,
        "equity": 96033.43,
        "margin": 0.0,
        "margin_free": 96033.43,
        "leverage": 100,
    }
    mt5.health_check.return_value = {"connected": True, "status": "connected", "server": "MetaQuotes-Demo", "login": 5060453829}
    mt5.get_open_positions.return_value = []
    mt5.get_open_orders.return_value = []
    exe = SimpleNamespace(settings=SimpleNamespace(execution_mode=ExecutionMode.MT5_DEMO, allow_live_execution=False), positions={})
    risk = SimpleNamespace(settings=SimpleNamespace(model_dump=lambda: {"max_risk_per_trade_pct": 0.4, "max_daily_loss_pct": 2.0}))
    md = SimpleNamespace(registry=SimpleNamespace(list_symbols=lambda: ["EURUSD", "XAUUSD", "BTC"]))
    return SimpleNamespace(sqlite=sqlite, mt5=mt5, execution=exe, risk=risk, market_data=md)


def test_cycle13_phase_isolation_baseline_and_restart_persistence(tmp_path: Path) -> None:
    db_path = tmp_path / "cycle13_test.db"
    sqlite = SQLiteStore(db_path=db_path)
    sqlite.initialize()
    svc = _mock_services(sqlite)

    # Insert 2 pre-Cycle-13 historical trades (without phase_id, simulating legacy -$2,716.29 records)
    old_t1 = MT5TradeRecord(
        trade_id="mtrd_hist_1",
        internal_order_id="mord_hist_1",
        position_ticket=1001,
        symbol="GBPCHF",
        direction="BUY",
        entry_price=1.11421,
        exit_price=1.11353,
        executed_volume=14.67,
        realized_pnl=-1144.96,
        strategy_id="TF_01",
        opened_at_utc=(datetime.now(UTC) - timedelta(days=1)).isoformat(),
        closed_at_utc=(datetime.now(UTC) - timedelta(hours=12)).isoformat(),
    )
    old_t2 = MT5TradeRecord(
        trade_id="mtrd_hist_2",
        internal_order_id="mord_hist_2",
        position_ticket=1002,
        symbol="AUDUSD",
        direction="SELL",
        entry_price=0.64099,
        exit_price=0.64171,
        executed_volume=13.11,
        realized_pnl=-943.92,
        strategy_id="MR_01",
        opened_at_utc=(datetime.now(UTC) - timedelta(days=1)).isoformat(),
        closed_at_utc=(datetime.now(UTC) - timedelta(hours=11)).isoformat(),
    )
    sqlite.upsert_execution_trade(old_t1.model_dump(mode="json"))
    sqlite.upsert_execution_trade(old_t2.model_dump(mode="json"))

    mgr = TradingPhaseManager(sqlite)
    baseline_row = mgr.initialize_cycle_13(svc)
    assert baseline_row["phase_id"] == CYCLE_13_PHASE_ID
    assert baseline_row["baseline"]["account_snapshot"]["balance"] == 96033.43
    assert baseline_row["baseline"]["allow_live_execution"] is False

    # Before any Cycle 13 trade: Cycle 13 must show 0 trades & 0.0 PnL, Historical must show 2 trades & -2088.88
    dash0 = mgr.get_phase_dashboard(svc)
    assert dash0["cycle_13_performance"]["executed_trades"] == 0
    assert dash0["cycle_13_performance"]["realized_pnl"] == 0.0
    assert dash0["historical_phase"]["phase_id"] == HISTORICAL_PHASE_ID
    assert dash0["historical_phase"]["performance"]["executed_trades"] == 2
    assert dash0["historical_phase"]["performance"]["realized_pnl"] == -2088.88

    # Add 1 genuine Cycle 13 trade + 1 REJECTED Cycle 13 order (rejected must NOT count as executed trade)
    now_plus = (datetime.now(UTC) + timedelta(seconds=2)).isoformat()
    c13_trade = MT5TradeRecord(
        trade_id="mtrd_c13_1",
        internal_order_id="mord_c13_1",
        position_ticket=2001,
        symbol="XAUUSD",
        direction="BUY",
        entry_price=3647.50,
        exit_price=3655.50,
        executed_volume=0.05,
        realized_pnl=40.0,
        strategy_id="VOL_EXPANSION_BREAKOUT",
        phase_id=CYCLE_13_PHASE_ID,
        opened_at_utc=now_plus,
        closed_at_utc=now_plus,
    )
    sqlite.upsert_execution_trade(c13_trade.model_dump(mode="json"))

    rej_order = MT5ExecutionOrder(
        internal_order_id="mord_c13_rej",
        approval_id="apv_1",
        trade_intent_id="ti_1",
        idempotency_key="idem_1",
        symbol="EURUSD",
        direction="BUY",
        order_type="MARKET_BUY",
        requested_volume=0.05,
        requested_sl=1.0600,
        status=ExecutionOrderStatus.REJECTED,
        phase_id=CYCLE_13_PHASE_ID,
    )
    sqlite.upsert_execution_order(rej_order.model_dump(mode="json"))

    # Simulate backend restart by creating a fresh SQLiteStore + TradingPhaseManager
    sqlite2 = SQLiteStore(db_path=db_path)
    sqlite2.initialize()
    mgr2 = TradingPhaseManager(sqlite2)
    dash1 = mgr2.get_phase_dashboard(_mock_services(sqlite2))

    # Cycle 13 shows ONLY the 1 genuine Cycle 13 trade, +40.0 PnL, 100% WR, and 100% order rejection rate
    c13p = dash1["cycle_13_performance"]
    assert c13p["executed_trades"] == 1
    assert c13p["buy_trades"] == 1
    assert c13p["sell_trades"] == 0
    assert c13p["realized_pnl"] == 40.0
    assert c13p["win_rate_pct"] == 100.0
    assert c13p["rejected_orders"] == 1
    assert c13p["strategy_breakdown"][0]["strategy_id"] == "VOL_EXPANSION_BREAKOUT"
    assert c13p["instrument_breakdown"][0]["symbol"] == "XAUUSD"

    # Historical records remain untouched and preserved
    assert dash1["historical_phase"]["performance"]["executed_trades"] == 2
    assert dash1["historical_phase"]["performance"]["realized_pnl"] == -2088.88

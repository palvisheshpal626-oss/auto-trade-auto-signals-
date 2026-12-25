"""Tests for Bulk BUY/SELL/CLOSE Console, M18 Aggregate Risk, and retcode=10027 Diagnostics."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.execution.bulk_executor import BulkOrderExecutor, BulkOrderRequest, parse_bulk_command
from app.execution.models import ExecutionMode, MT5ActivePosition
from app.execution.position_manager import ActivePositionManager
from app.risk.models import RiskSettings


def _make_mock_mt5(retcode: int = 10009, equity: float = 100000.0):
    mt5 = MagicMock()
    mt5.get_trade_constants.return_value = {
        "ORDER_TYPE_BUY": 0,
        "ORDER_TYPE_SELL": 1,
        "TRADE_ACTION_DEAL": 1,
        "ORDER_TIME_GTC": 0,
        "ORDER_FILLING_IOC": 1,
        "TRADE_RETCODE_DONE": 10009,
        "TRADE_RETCODE_DONE_PARTIAL": 10010,
    }
    mt5.is_connected = True
    mt5.select_filling_mode.return_value = 1
    mt5.terminal_info.return_value = {"connected": True, "trade_allowed": retcode != 10027}
    mt5.get_account_info.return_value = {
        "login": 5060453829,
        "balance": equity,
        "equity": equity,
        "margin_free": equity,
        "currency": "USD",
    }
    mt5.symbol_info.return_value = SimpleNamespace(
        trade_mode=4,
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
        spread=10,
        point=0.00001,
        trade_tick_size=0.00001,
        trade_tick_value=1.0,
        digits=5,
    )
    mt5.symbol_info_tick.return_value = SimpleNamespace(bid=1.0800, ask=1.0801)
    mt5.positions_get.return_value = []
    mt5.order_calc_margin.return_value = 10.8
    mt5.order_calc_profit.return_value = -25.0
    counter = {"n": 1000}

    def _order_send(req):
        counter["n"] += 1
        return {
            "retcode": retcode,
            "order": counter["n"],
            "price": req["price"],
            "volume": req["volume"],
            "comment": "Request executed" if retcode == 10009 else "AutoTrading disabled by client",
        }

    mt5.order_send.side_effect = _order_send
    return mt5


def _make_bulk_executor(mt5, equity: float = 100000.0):
    risk = MagicMock()
    risk.kill_switch.global_emergency_stop = False
    risk.kill_switch.global_trading_enabled = True
    risk.drawdown.daily_drawdown_pct = 0.0
    risk.drawdown.total_drawdown_pct = 0.0
    risk.settings = RiskSettings(max_open_positions=100)
    exe = MagicMock()
    exe.settings = SimpleNamespace(
        execution_mode=ExecutionMode.MT5_DEMO, allow_live_execution=False
    )
    exe.orders = {}
    return BulkOrderExecutor(mt5=mt5, risk_engine=risk, exe_engine=exe)


@pytest.mark.asyncio
async def test_bulk_buy_20_50_sell_20_and_varied_lots() -> None:
    mt5 = _make_mock_mt5(retcode=10009)
    bulk = _make_bulk_executor(mt5)

    # 1. 20 separate BUY orders
    b20 = bulk.start_batch(
        BulkOrderRequest(
            symbol="EURUSD", direction="BUY", order_count=20, lot_size=0.01, confirm=True
        )
    )
    while b20.state == "RUNNING":
        await asyncio.sleep(0.05)
    assert b20.confirmed == 20
    assert b20.total_executed_volume == 0.20

    # 2. 50 separate BUY orders
    b50 = bulk.start_batch(
        BulkOrderRequest(
            symbol="EURUSD", direction="BUY", order_count=50, lot_size=0.01, confirm=True
        )
    )
    while b50.state == "RUNNING":
        await asyncio.sleep(0.05)
    assert b50.confirmed == 50
    assert b50.total_executed_volume == 0.50

    # 3. 20 separate SELL orders
    s20 = bulk.start_batch(
        BulkOrderRequest(
            symbol="EURUSD", direction="SELL", order_count=20, lot_size=0.01, confirm=True
        )
    )
    while s20.state == "RUNNING":
        await asyncio.sleep(0.05)
    assert s20.confirmed == 20
    assert s20.total_executed_volume == 0.20

    # 4. Different lot size per order
    bv = bulk.start_batch(
        BulkOrderRequest(
            symbol="EURUSD",
            direction="BUY",
            order_count=3,
            lot_size=0.01,
            lot_sizes=[0.01, 0.02, 0.03],
            confirm=True,
        )
    )
    while bv.state == "RUNNING":
        await asyncio.sleep(0.05)
    assert bv.confirmed == 3
    assert bv.total_executed_volume == 0.06
    assert len({r.idempotency_key for r in bv.results}) == 3


def test_risk_rejection_and_command_parser() -> None:
    mt5 = _make_mock_mt5(retcode=10009, equity=10.0)
    mt5.order_calc_margin.return_value = 50.0
    bulk = _make_bulk_executor(mt5, equity=10.0)
    pv = bulk.preview_bulk(
        BulkOrderRequest(
            symbol="EURUSD", direction="BUY", order_count=50, lot_size=0.10, confirm=False
        )
    )
    assert pv.risk_approved is False
    assert len(pv.blocking_reasons) > 0

    parsed = parse_bulk_command("50 BUY EURUSD 0.01 LOT")
    assert parsed.action == "OPEN"
    assert parsed.order_count == 50
    assert parsed.symbol == "EURUSD"
    assert parsed.lot_size == 0.01


def test_mt5_10027_diagnostic_and_partial_close() -> None:
    mt5_off = _make_mock_mt5(retcode=10027)
    pm_off = ActivePositionManager(mt5_off)
    pos = MT5ActivePosition(
        internal_trade_id="tr_1",
        internal_order_id="ord_1",
        position_ticket=999,
        symbol="EURUSD",
        direction="BUY",
        volume=0.10,
        initial_volume=0.10,
        entry_price=1.0800,
        current_price=1.0810,
    )
    ok, msg, tr = pm_off.close_position(pos, fraction=1.0, exit_reason="TEST")
    assert ok is False
    assert "10027" in msg and "Algo Trading" in msg
    assert pos.status == "OPEN" and pos.volume == 0.10
    assert tr is None

    # Partial close 50% when Algo Trading is ON
    mt5_on = _make_mock_mt5(retcode=10009)
    pm_on = ActivePositionManager(mt5_on)
    ok2, _, tr2 = pm_on.close_position(pos, fraction=0.5, exit_reason="PARTIAL")
    assert ok2 is True
    assert pos.volume == 0.05
    assert tr2 is not None


@pytest.mark.asyncio
async def test_uncertain_execution_reconciles_without_duplicate_retry() -> None:
    mt5 = _make_mock_mt5(retcode=10009)
    mt5.order_send.side_effect = lambda req: None
    bulk = _make_bulk_executor(mt5)
    req = BulkOrderRequest(
        symbol="EURUSD", direction="BUY", order_count=1, lot_size=0.01, confirm=True
    )
    b = bulk.start_batch(req)
    tag = f"M19_{b.results[0].idempotency_key[:14]}"
    mt5.positions_get.return_value = [SimpleNamespace(ticket=777, comment=tag, price_open=1.0801)]
    await asyncio.sleep(0.2)
    assert b.confirmed == 1
    assert b.results[0].position_ticket == 777
    assert "Reconciled" in b.results[0].comment

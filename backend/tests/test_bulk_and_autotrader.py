"""Tests for Module 1 (Bulk Parser, Aggregate M18 Preview, Async Batch Executor) & Module 7."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.execution.auto_trader import AutoTraderConfig, AutoTraderController, AutoTraderMode
from app.execution.bulk_executor import BulkOrderRequest, parse_bulk_command
from app.execution.engine import MT5ExecutionEngine
from app.execution.models import ExecutionMode
from app.intelligence.news_macro.engine import NewsMacroEngine
from app.market_data.engine import MarketDataEngine
from app.market_data.mt5_service import MT5Service
from app.persistence.duckdb_store import DuckDBStore
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore
from app.research.data_manager import HistoricalDataManager
from app.risk.engine import IndependentRiskEngine


def test_bulk_command_parser_cases() -> None:
    p1 = parse_bulk_command("50 BUY EURUSD")
    assert p1.action == "OPEN"
    assert p1.order_count == 50
    assert p1.direction == "BUY"
    assert p1.symbol == "EURUSD"
    assert p1.ambiguous is True
    assert "lot_size" in p1.missing_fields

    p2 = parse_bulk_command("BUY 50 EURUSD 0.01 LOT")
    assert p2.ambiguous is False
    assert p2.order_count == 50
    assert p2.lot_size == 0.01
    assert p2.symbol == "EURUSD"

    p3 = parse_bulk_command("SELL 25 XAUUSD 0.02 LOT SL 2650 TP 2600")
    assert p3.ambiguous is False
    assert p3.direction == "SELL"
    assert p3.order_count == 25
    assert p3.lot_size == 0.02
    assert p3.sl == 2650.0
    assert p3.tp == 2600.0

    c1 = parse_bulk_command("CLOSE 50 BUY")
    assert c1.action == "CLOSE" and c1.order_count == 50 and c1.direction == "BUY"

    c2 = parse_bulk_command("CLOSE ALL SELL")
    assert c2.action == "CLOSE" and c2.direction == "SELL" and not c2.ambiguous

    c3 = parse_bulk_command("CLOSE ALL EURUSD")
    assert c3.action == "CLOSE" and c3.symbol == "EURUSD" and not c3.ambiguous

    c4 = parse_bulk_command("CLOSE 25% POSITIONS")
    assert c4.action == "CLOSE" and c4.close_pct == 25.0 and not c4.ambiguous


@pytest.mark.asyncio
async def test_bulk_aggregate_m18_and_async_batch_execution(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sqlite = SQLiteStore(tmp_path / "bulk.db")
    sqlite.initialize()
    duckdb_store = DuckDBStore(tmp_path / "bulk.duckdb", tmp_path / "parquet")
    redis_store = RedisStore("redis://127.0.0.1:6399/0", enabled=False)
    supa = SupabaseStore(url="", service_role_key="")

    mt5 = MT5Service(terminal_path="")
    md = MarketDataEngine(mt5=mt5, redis=redis_store, sqlite=sqlite)
    news = NewsMacroEngine(market_data=md, sqlite=sqlite, redis=redis_store, supabase=supa)
    dm = HistoricalDataManager(market_data=md, duckdb_store=duckdb_store)
    risk = IndependentRiskEngine(
        market_data=md,
        news_macro=news,
        data_manager=dm,
        sqlite_store=sqlite,
        redis_store=redis_store,
        supabase_store=supa,
    )
    await risk.start()
    exe = MT5ExecutionEngine(
        mt5=mt5,
        risk_engine=risk,
        sqlite_store=sqlite,
        redis_store=redis_store,
        supabase_store=supa,
    )
    exe.settings.execution_mode = ExecutionMode.MT5_DEMO

    monkeypatch.setattr(mt5, "_connected", True)
    monkeypatch.setattr(
        mt5,
        "symbol_info",
        lambda sym: SimpleNamespace(
            point=0.00001, volume_min=0.01, volume_max=100.0, volume_step=0.01, trade_mode=4
        ),
    )
    monkeypatch.setattr(
        mt5, "symbol_info_tick", lambda sym: SimpleNamespace(bid=1.0739, ask=1.0740)
    )
    monkeypatch.setattr(mt5, "get_account_info", lambda: {"margin_free": 50000.0})
    monkeypatch.setattr(mt5, "get_terminal_info", lambda: {"trade_allowed": True})
    monkeypatch.setattr(mt5, "order_calc_margin", lambda a, s, v, p: round(v * 1000.0, 2))
    monkeypatch.setattr(mt5, "positions_get", lambda symbol=None: [])
    monkeypatch.setattr(
        mt5,
        "order_send",
        lambda req: {"retcode": 10009, "order": 9001, "price": req["price"], "comment": "OK"},
    )

    # 1. Aggregate M18 check rejects 50 orders when max_open_positions == 10
    bad_prev = exe.bulk.preview_bulk(
        BulkOrderRequest(symbol="EURUSD", direction="BUY", order_count=50, lot_size=0.01)
    )
    assert bad_prev.risk_approved is False
    assert bad_prev.safe_max_orders == 10

    # 2. Valid 5-order batch succeeds with 5 separate confirmed orders
    good_prev = exe.bulk.preview_bulk(
        BulkOrderRequest(symbol="EURUSD", direction="BUY", order_count=5, lot_size=0.01)
    )
    assert good_prev.risk_approved is True
    assert good_prev.total_volume == 0.05

    batch = exe.bulk.start_batch(
        BulkOrderRequest(
            symbol="EURUSD", direction="BUY", order_count=5, lot_size=0.01, confirm=True
        )
    )
    st = exe.bulk.batches[batch.batch_id]
    for _ in range(40):
        if st.state != "RUNNING":
            break
        await asyncio.sleep(0.05)
    assert st.state == "COMPLETED"
    assert st.confirmed == 5
    assert st.rejected == 0

    # 3. AutoTrader rejects AUTONOMOUS_DEMO without explicit confirmation
    at = AutoTraderController(SimpleNamespace(execution=exe))
    with pytest.raises(ValueError):
        at.set_mode(
            AutoTraderConfig(mode=AutoTraderMode.AUTONOMOUS_DEMO, confirm_autonomous_demo=False)
        )
    await risk.stop()

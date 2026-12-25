"""Verification Tests for Custom Money-Based SL/TP, M18/M19 Integration & Fake-Data Audit."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.execution.engine import MT5ExecutionEngine
from app.execution.models import ExecutionMode, MT5ActivePosition
from app.intelligence.news_macro.engine import NewsMacroEngine
from app.market_data.engine import MarketDataEngine
from app.market_data.models import InstrumentCategory
from app.market_data.mt5_service import MT5Service
from app.market_data.normalizer import MarketDataNormalizer
from app.persistence.duckdb_store import DuckDBStore
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore
from app.research.data_manager import HistoricalDataManager
from app.risk.engine import IndependentRiskEngine
from app.risk.models import (
    MoneyManagementSettings,
    RiskAccountSnapshot,
    RiskMode,
    RiskValidationRequest,
)
from app.risk.money_management import MoneyManagementCalculator


def _make_symbol_info(
    name: str = "EURUSD",
    point: float = 0.00001,
    digits: int = 5,
    tick_size: float = 0.00001,
    tick_value: float = 1.0,
    contract_size: float = 100_000.0,
    stops_level: int = 10,
) -> SimpleNamespace:
    return SimpleNamespace(
        name=name,
        point=point,
        digits=digits,
        trade_tick_size=tick_size,
        trade_tick_value=tick_value,
        trade_contract_size=contract_size,
        trade_stops_level=stops_level,
        trade_freeze_level=0,
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
        trade_mode=4,
    )


def test_money_sl_tp_calculations_multi_symbol_and_mt5_calc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mt5 = MT5Service(terminal_path="")
    calc = MoneyManagementCalculator(mt5=mt5)

    # 1. EURUSD BUY 0.10 lot, $100 TP / $50 SL with $7/lot commission
    monkeypatch.setattr(mt5, "symbol_info", lambda sym: _make_symbol_info("EURUSD"))
    monkeypatch.setattr(
        mt5,
        "order_calc_profit",
        lambda action, sym, vol, p_open, p_close: round((p_close - p_open) * 100_000.0 * vol, 2),
    )
    q_buy = calc.calculate_quote(
        symbol="EURUSD",
        direction="BUY",
        volume=0.10,
        entry_price=1.10000,
        tp_amount=100.0,
        sl_amount=50.0,
        commission_per_lot=7.0,
    )
    assert q_buy.broker_valid is True
    assert q_buy.calculation_method == "MT5_ORDER_CALC_PROFIT"
    assert q_buy.calculated_tp_price is not None and q_buy.calculated_tp_price > 1.10000
    assert q_buy.calculated_sl_price is not None and q_buy.calculated_sl_price < 1.10000
    assert q_buy.estimated_commission == 0.70
    assert abs((q_buy.estimated_net_tp_money or 0.0) - 100.0) <= 0.25
    assert (q_buy.estimated_net_sl_money or 0.0) <= 50.05

    # 2. SELL $200 TP / $100 SL on 1.00 lot
    monkeypatch.setattr(
        mt5,
        "order_calc_profit",
        lambda action, sym, vol, p_open, p_close: round((p_open - p_close) * 100_000.0 * vol, 2),
    )
    q_sell = calc.calculate_quote(
        symbol="EURUSD",
        direction="SELL",
        volume=1.00,
        entry_price=1.10000,
        tp_amount=200.0,
        sl_amount=100.0,
    )
    assert q_sell.broker_valid is True
    assert q_sell.calculated_tp_price is not None and q_sell.calculated_tp_price < 1.10000
    assert q_sell.calculated_sl_price is not None and q_sell.calculated_sl_price > 1.10000
    assert abs((q_sell.estimated_net_tp_money or 0.0) - 200.0) <= 0.25

    # 3. Broker stops_level violation must fail broker_valid
    monkeypatch.setattr(
        mt5, "symbol_info", lambda sym: _make_symbol_info("EURUSD", stops_level=5000)
    )
    q_bad = calc.calculate_quote(
        symbol="EURUSD",
        direction="BUY",
        volume=1.00,
        entry_price=1.10000,
        tp_amount=100.0,
        sl_amount=50.0,
    )
    assert q_bad.broker_valid is False
    assert any("stops_level" in err for err in q_bad.validation_errors)


def test_normalizer_does_not_fake_crypto_contract_size() -> None:
    norm = MarketDataNormalizer()
    sym = norm.normalize_symbol(
        {"name": "BTCUSD", "path": "Crypto\\BTCUSD", "digits": 2, "point": 0.01}
    )
    assert sym.category == InstrumentCategory.CRYPTO
    assert sym.contract_size == 1.0


@pytest.mark.asyncio
async def test_m18_m19_money_sl_tp_integration_and_monitoring(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sqlite = SQLiteStore(tmp_path / "m18_m19_money.db")
    sqlite.initialize()
    duckdb_store = DuckDBStore(tmp_path / "m18.duckdb", tmp_path / "parquet")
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

    monkeypatch.setattr(mt5, "symbol_info", lambda sym: _make_symbol_info("EURUSD", stops_level=5))
    monkeypatch.setattr(mt5, "order_calc_profit", lambda *args, **kwargs: None)

    mm = risk.update_money_settings(
        MoneyManagementSettings(
            active_risk_mode=RiskMode.FIXED_MONEY_SL_TP,
            enable_money_tp=True,
            enable_money_sl=True,
            take_profit_amount=100.0,
            stop_loss_amount=200.0,
            apply_to_new_trades=True,
            apply_to_existing_positions=False,
        )
    )
    assert mm.take_profit_amount == 100.0
    assert mm.stop_loss_amount == 200.0

    # Validate TradeIntent via M18 and verify ApprovedOrder carries calculated money SL/TP
    now_iso = datetime.now(UTC).isoformat()
    req = RiskValidationRequest(
        trade_intent_id="ti_money_01",
        symbol="EURUSD",
        direction="BUY",
        entry_price=1.10000,
        stop_loss=1.09500,
        take_profit=1.11000,
        bid=1.09990,
        ask=1.10000,
        quote_timestamp_utc=now_iso,
        account_context="MT5_DEMO",
        account_override=RiskAccountSnapshot(
            account_context="MT5_DEMO",
            account_id="demo_1",
            balance=10000.0,
            equity=10000.0,
            free_margin=9500.0,
            used_margin=500.0,
        ),
    )
    res = risk.validate_trade_intent(req)
    assert res.approved is True
    assert res.approved_order is not None
    assert res.approved_order.active_risk_mode == "FIXED_MONEY_SL_TP"
    assert res.approved_order.money_management is not None
    assert res.approved_order.money_management["requested_tp_amount"] == 100.0
    assert res.approved_order.money_management["requested_sl_amount"] == 200.0

    # M19 monitoring closes open position when net PnL hits configured money TP
    exe = MT5ExecutionEngine(
        mt5=mt5,
        risk_engine=risk,
        sqlite_store=sqlite,
        redis_store=redis_store,
        supabase_store=supa,
    )
    exe.settings.execution_mode = ExecutionMode.MT5_DEMO

    pos = MT5ActivePosition(
        internal_trade_id="mtrd_1",
        internal_order_id="mord_1",
        position_ticket=777001,
        symbol="EURUSD",
        direction="BUY",
        volume=0.10,
        initial_volume=0.10,
        entry_price=1.10000,
        current_price=1.11000,
        sl=1.08000,
        tp=1.11000,
        configured_tp_money=100.0,
        configured_sl_money=200.0,
        active_risk_mode="FIXED_MONEY_SL_TP",
        sl_tp_verified=True,
    )
    exe.positions[777001] = pos

    # Must reject opt-in apply without apply_to_existing_positions=True or confirm=True
    with pytest.raises(ValueError):
        exe.apply_money_settings_to_open_positions(confirm=False)
    with pytest.raises(ValueError):
        exe.apply_money_settings_to_open_positions(confirm=True)

    # Simulate broker reporting profit >= $100 -> M19 reconciler closes with MONEY_TP_REACHED
    monkeypatch.setattr(
        mt5,
        "positions_get",
        lambda symbol=None: [
            {
                "ticket": 777001,
                "symbol": "EURUSD",
                "type": 0,
                "volume": 0.10,
                "price_open": 1.10000,
                "price_current": 1.11010,
                "sl": 1.08000,
                "tp": 1.11000,
                "profit": 101.0,
                "swap": 0.0,
            }
        ],
    )
    monkeypatch.setattr(
        mt5, "symbol_info_tick", lambda sym: SimpleNamespace(bid=1.11010, ask=1.11020)
    )
    monkeypatch.setattr(
        mt5,
        "order_send",
        lambda order_req: {"retcode": 10009, "price": 1.11010, "comment": "MONEY_TP_REACHED"},
    )

    exe.reconcile_once()
    assert exe.positions[777001].status == "CLOSED"
    assert exe.trades[0].exit_reason == "MONEY_TP_REACHED"
    await risk.stop()

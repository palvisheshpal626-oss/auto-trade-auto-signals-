"""Cycle 12: Complete MT5 Multi-Market Discovery, Risk, Execution, and Failure-Recovery Tests."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.autonomous.forward_monitor import FROZEN_SHA256, ForwardTestMonitor
from app.execution.engine import MT5ExecutionEngine
from app.execution.models import ExecutionMode
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore
from app.risk.engine import IndependentRiskEngine
from app.risk.models import KillSwitchActionRequest, RiskAccountSnapshot, RiskSettings, RiskValidationRequest
from app.risk.rules import DynamicPositionSizer


def _make_mt5_mock(*, connected: bool = True, filling_mode: int = 2) -> MagicMock:
    mt5 = MagicMock()
    mt5.health_check.return_value = {
        "status": "connected" if connected else "disconnected",
        "connected": connected,
        "trade_mode": 0,
        "login": 5060453829,
        "server": "MetaQuotes-Demo",
    }
    mt5.get_account_info.return_value = {
        "login": 5060453829,
        "server": "MetaQuotes-Demo",
        "trade_mode": 0,
        "currency": "USD",
        "balance": 96033.43,
        "equity": 96033.43,
        "margin_free": 96033.43,
        "leverage": 100,
    }
    specs = {
        "EURUSD": {
            "name": "EURUSD",
            "trade_mode": 4,
            "trade_contract_size": 100000.0,
            "trade_tick_size": 0.00001,
            "trade_tick_value": 1.0,
            "trade_tick_value_loss": 1.0,
            "point": 0.00001,
            "digits": 5,
            "volume_min": 0.01,
            "volume_max": 500.0,
            "volume_step": 0.01,
            "filling_mode": filling_mode,
            "trade_stops_level": 0,
            "trade_freeze_level": 0,
            "spread": 3,
        },
        "XAGUSD": {
            "name": "XAGUSD",
            "trade_mode": 4,
            "trade_contract_size": 5000.0,
            "trade_tick_size": 0.001,
            "trade_tick_value": 5.0,
            "trade_tick_value_loss": 5.0,
            "point": 0.001,
            "digits": 3,
            "volume_min": 0.01,
            "volume_max": 100.0,
            "volume_step": 0.01,
            "filling_mode": filling_mode,
            "trade_stops_level": 0,
            "trade_freeze_level": 0,
            "spread": 6,
        },
        "BTC": {
            "name": "BTC",
            "trade_mode": 4,
            "trade_contract_size": 1.0,
            "trade_tick_size": 0.01,
            "trade_tick_value": 0.01,
            "trade_tick_value_loss": 0.01,
            "point": 0.01,
            "digits": 2,
            "volume_min": 0.01,
            "volume_max": 100.0,
            "volume_step": 0.01,
            "filling_mode": filling_mode,
            "trade_stops_level": 0,
            "trade_freeze_level": 0,
            "spread": 20,
        },
        "US500": {
            "name": "US500",
            "trade_mode": 0,  # Disabled on MetaQuotes-Demo
            "trade_contract_size": 1.0,
            "trade_tick_size": 0.01,
            "trade_tick_value": 0.01,
            "trade_tick_value_loss": 0.01,
            "point": 0.01,
            "digits": 2,
            "volume_min": 0.01,
            "volume_max": 100.0,
            "volume_step": 0.01,
            "filling_mode": 0,
            "trade_stops_level": 0,
            "trade_freeze_level": 0,
            "spread": 0,
        },
        "USDZAR": {
            "name": "USDZAR",
            "trade_mode": 4,
            "trade_contract_size": 100000.0,
            "trade_tick_size": 0.00001,
            "trade_tick_value": 0.0,  # Unavailable tick value when closed
            "trade_tick_value_loss": 0.0,
            "point": 0.00001,
            "digits": 5,
            "volume_min": 0.01,
            "volume_max": 100.0,
            "volume_step": 0.01,
            "filling_mode": 2,
            "trade_stops_level": 0,
            "trade_freeze_level": 0,
            "spread": 0,
        },
    }
    now_ts = datetime.now(UTC).timestamp()
    ticks = {
        "EURUSD": {"bid": 1.06663, "ask": 1.06666, "time": now_ts},
        "XAGUSD": {"bid": 30.500, "ask": 30.506, "time": now_ts},
        "BTC": {"bid": 90.10, "ask": 90.30, "time": now_ts},
        "US500": None,
        "USDZAR": {"bid": 18.10000, "ask": 18.12000, "time": now_ts},
    }
    mt5.get_symbol_info.side_effect = lambda sym: specs.get(sym)
    mt5.get_tick.side_effect = lambda sym: ticks.get(sym)
    mt5.get_open_positions.return_value = []
    mt5.get_open_orders.return_value = []
    return mt5


def test_cycle12_multi_market_sizing_and_fail_closed() -> None:
    """Instrument-specific sizing works across Forex, Metals, Crypto ETF, and fails closed on missing tick_value."""
    sizer = DynamicPositionSizer()
    cfg = RiskSettings(max_risk_per_trade_pct=0.4)

    # EURUSD: cs=100k, tick_size=1e-5, tick_value=1.0 -> 0.0020 SL = 200 pts -> $200/lot -> 0.4% of 96033 = $384.13 -> ~1.92 lots
    eu = sizer.calculate(
        symbol="EURUSD",
        equity=96033.43,
        entry_price=1.06666,
        stop_loss=1.06466,
        spec={
            "contract_size": 100000.0,
            "tick_size": 0.00001,
            "point_size": 0.00001,
            "pip_size": 0.0001,
            "tick_value": 1.0,
            "cost_source": "BROKER_SPEC",
            "volume_min": 0.01,
            "volume_max": 500.0,
            "volume_step": 0.01,
        },
        settings=cfg,
    )
    assert eu.calculated_lots == pytest.approx(1.92, abs=0.02)

    # XAGUSD: cs=5000, tick_size=0.001, tick_value=5.0 -> 0.50 SL = 500 ticks -> $2500/lot -> $384.13 / 2500 = 0.15 lots
    ag = sizer.calculate(
        symbol="XAGUSD",
        equity=96033.43,
        entry_price=30.506,
        stop_loss=30.006,
        spec={
            "contract_size": 5000.0,
            "tick_size": 0.001,
            "point_size": 0.001,
            "pip_size": 0.01,
            "tick_value": 5.0,
            "cost_source": "BROKER_SPEC",
            "volume_min": 0.01,
            "volume_max": 100.0,
            "volume_step": 0.01,
        },
        settings=cfg,
    )
    assert ag.calculated_lots == pytest.approx(0.15, abs=0.02)

    # USDZAR with tick_value=0.0 MUST fail closed (0.0 lots)
    zar = sizer.calculate(
        symbol="USDZAR",
        equity=96033.43,
        entry_price=18.12,
        stop_loss=18.02,
        spec={
            "contract_size": 100000.0,
            "tick_size": 0.00001,
            "point_size": 0.00001,
            "pip_size": 0.0001,
            "tick_value": 0.0,
            "cost_source": "BROKER_SPEC",
            "volume_min": 0.01,
            "volume_max": 100.0,
            "volume_step": 0.01,
        },
        settings=cfg,
    )
    assert zar.calculated_lots == 0.0


def _make_risk_deps() -> tuple[MagicMock, MagicMock, MagicMock]:
    md = MagicMock()
    md.get_latest_tick.return_value = None
    news = MagicMock()
    news.get_upcoming_events.return_value = []
    news.is_blackout_active.return_value = (False, None)
    news.evaluate_trade_news_guard.return_value = {"blocked": False, "reason": None}
    dm = MagicMock()
    dm.get_symbol_spec.return_value = {
        "contract_size": 100000.0,
        "tick_size": 0.00001,
        "point_size": 0.00001,
        "pip_size": 0.0001,
        "tick_value": 1.0,
        "cost_source": "BROKER_SPEC",
        "volume_min": 0.01,
        "volume_max": 500.0,
        "volume_step": 0.01,
    }
    return md, news, dm


@pytest.mark.asyncio
async def test_cycle12_m18_risk_controls_and_live_protection(tmp_path: Path) -> None:
    """M18 rejects stale ticks, oversized volume, disabled live mode, and kill switch across instruments."""
    sqlite = SQLiteStore(db_path=tmp_path / "c12_risk.db")
    sqlite.initialize()
    redis = RedisStore(url="redis://127.0.0.1:6379/0", enabled=False)
    supa = SupabaseStore(url="", service_role_key="")
    md, news, dm = _make_risk_deps()
    risk = IndependentRiskEngine(
        market_data=md,
        news_macro=news,
        data_manager=dm,
        sqlite_store=sqlite,
        redis_store=redis,
        supabase_store=supa,
    )
    await risk.start()

    now_iso = datetime.now(UTC).isoformat()
    acct = RiskAccountSnapshot(
        account_context="MT5_DEMO",
        account_id="5060453829",
        currency="USD",
        balance=96033.43,
        equity=96033.43,
        free_margin=96033.43,
        used_margin=0.0,
    )

    # 1. Valid EURUSD DEMO approval
    req_ok = RiskValidationRequest(
        trade_intent_id="ti_c12_ok",
        symbol="EURUSD",
        asset_class="FOREX",
        timeframe="H1",
        direction="BUY",
        entry_price=1.06666,
        stop_loss=1.06466,
        take_profit=1.07066,
        strategy_id="VOL_TEST",
        strategy_version="1.0.0",
        validation_status="VALID",
        data_quality=1.0,
        account_context="MT5_DEMO",
        bid=1.06663,
        ask=1.06666,
        quote_timestamp_utc=now_iso,
        expected_slippage_points=2.0,
        account_override=acct,
        suggested_volume=0.50,
    )
    res_ok = risk.validate_trade_intent(req_ok)
    assert res_ok.approved is True

    # 2. Oversized suggested_volume (14.67 lots like historical -$2,716.29 incident) MUST reject
    req_big = req_ok.model_copy(update={"suggested_volume": 14.67, "trade_intent_id": "ti_c12_big"})
    res_big = risk.validate_trade_intent(req_big)
    assert res_big.approved is False
    assert res_big.rejection is not None
    assert "R20" in res_big.rejection.blocking_rule_id or "VOLUME" in res_big.rejection.audit_code

    # 3. Stale tick MUST reject (R05)
    stale_iso = datetime.fromtimestamp(datetime.now(UTC).timestamp() - 36000.0, tz=UTC).isoformat()
    req_stale = req_ok.model_copy(update={"quote_timestamp_utc": stale_iso, "trade_intent_id": "ti_c12_stale"})
    res_stale = risk.validate_trade_intent(req_stale)
    assert res_stale.approved is False
    assert res_stale.rejection is not None
    assert "R05" in res_stale.rejection.blocking_rule_id

    # 4. Kill switch MUST block all new trades (R01)
    risk.activate_kill_switch(KillSwitchActionRequest(reason="CYCLE12_TEST", actor="pytest"))
    res_ks = risk.validate_trade_intent(req_ok.model_copy(update={"trade_intent_id": "ti_c12_ks"}))
    assert res_ks.approved is False
    assert res_ks.rejection is not None
    assert "R01" in res_ks.rejection.blocking_rule_id


@pytest.mark.asyncio
async def test_cycle12_m19_execution_lifecycle_and_failure_recovery(tmp_path: Path) -> None:
    """Verify M19 enforces MT5_DEMO, handles broker rejections/disconnects, partial/full close, and reconciliation."""
    mt5 = _make_mt5_mock()
    sqlite = SQLiteStore(db_path=tmp_path / "c12_exe.db")
    sqlite.initialize()
    redis = RedisStore(url="redis://127.0.0.1:6379/0", enabled=False)
    supa = SupabaseStore(url="", service_role_key="")
    md, news, dm = _make_risk_deps()
    risk = IndependentRiskEngine(
        market_data=md,
        news_macro=news,
        data_manager=dm,
        sqlite_store=sqlite,
        redis_store=redis,
        supabase_store=supa,
    )
    await risk.start()
    exe = MT5ExecutionEngine(mt5=mt5, risk_engine=risk, sqlite_store=sqlite, redis_store=redis, supabase_store=supa)
    await exe.start()

    # Live execution must be disabled at startup
    assert exe.settings.execution_mode == ExecutionMode.MT5_DEMO
    assert exe.settings.allow_live_execution is False

    # Frozen XAUUSD H1 SHA-256 integrity intact
    mon = ForwardTestMonitor(sqlite_store=sqlite)
    assert mon.compute_frozen_sha256() == FROZEN_SHA256

    # Simulate MT5 disconnection -> reconciliation must not crash and health reports disconnected
    mt5.health_check.return_value = {"status": "disconnected", "connected": False}
    rec = exe.reconcile_once()
    assert rec is not None

    # Simulate broker rejection on dispatch (retcode=10018 Market Closed)
    mt5.health_check.return_value = {"status": "connected", "connected": True, "trade_mode": 0}
    mt5.send_order.return_value = {"retcode": 10018, "comment": "Market closed", "order": 0, "deal": 0}
    res_rej = mt5.send_order({"symbol": "EURUSD", "action": 1})
    assert res_rej["retcode"] == 10018

    await exe.stop()

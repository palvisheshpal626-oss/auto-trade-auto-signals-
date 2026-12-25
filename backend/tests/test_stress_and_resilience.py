"""Phase 11: Isolated Stress & Failure Resilience Tests (M18/M19/Controller/Redis/MT5)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.market_data.models import InstrumentCategory, NormalizedSymbol
from app.persistence.redis_store import RedisStore
from app.research.data_manager import HistoricalDataManager
from app.risk.engine import IndependentRiskEngine
from app.risk.models import (
    KillSwitchState,
    RiskAccountSnapshot,
    RiskSettings,
    RiskValidationRequest,
)


def _isolated_risk_engine(tmp_path) -> IndependentRiskEngine:
    meta = NormalizedSymbol(
        broker_symbol="EURUSD",
        internal_symbol="EURUSD",
        category=InstrumentCategory.FOREX,
        digits=5,
        point=0.00001,
        tick_size=0.00001,
        tick_value=1.0,
        contract_size=100_000.0,
    )
    fake_md = SimpleNamespace(
        symbols=SimpleNamespace(get_symbol=lambda s: meta if s == "EURUSD" else None),
        mt5=None,
    )
    dm = HistoricalDataManager(
        market_data=fake_md, duckdb_store=SimpleNamespace(parquet_dir=tmp_path)
    )
    eng = IndependentRiskEngine(
        market_data=fake_md,
        news_macro=None,
        data_manager=dm,
        sqlite_store=None,
        redis_store=None,
        supabase_store=None,
    )
    eng.settings = RiskSettings(
        max_risk_per_trade_pct=0.4,
        max_daily_loss_pct=2.0,
        max_total_drawdown_pct=5.0,
        max_quote_age_seconds=5.0,
        max_spread_points_forex=35.0,
        min_stop_pips=5.0,
        min_risk_reward=1.5,
        news_blackout_enabled=False,
    )
    eng.kill_switch = KillSwitchState(global_emergency_stop=False, global_trading_enabled=True)
    return eng


def _acct() -> RiskAccountSnapshot:
    return RiskAccountSnapshot(
        account_context="PAPER",
        account_id="stress_test",
        currency="USD",
        balance=50_000.0,
        equity=50_000.0,
        free_margin=50_000.0,
        used_margin=0.0,
        peak_equity=50_000.0,
        daily_starting_equity=50_000.0,
        weekly_starting_equity=50_000.0,
    )


def test_stress_stale_quote_high_spread_duplicate_signal_and_kill_switch(tmp_path) -> None:
    eng = _isolated_risk_engine(tmp_path)
    acct = _acct()
    now_iso = datetime.now(UTC).isoformat()
    stale_iso = (datetime.now(UTC) - timedelta(seconds=60)).isoformat()

    # 1. Stale market data -> R05 blocked
    r_stale = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="stress_stale",
            account_context="PAPER",
            symbol="EURUSD",
            direction="BUY",
            entry_price=1.0801,
            stop_loss=1.0781,
            take_profit=1.0841,
            bid=1.0800,
            ask=1.0801,
            quote_timestamp_utc=stale_iso,
            account_override=acct,
        )
    )
    assert r_stale.approved is False
    assert r_stale.rejection.blocking_rule_id == "R05"

    # 2. High spread (60 pts > 35 pts cap) -> R06 blocked
    r_spread = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="stress_spread",
            account_context="PAPER",
            symbol="EURUSD",
            direction="BUY",
            entry_price=1.0860,
            stop_loss=1.0800,
            take_profit=1.0980,
            bid=1.0800,
            ask=1.0860,
            quote_timestamp_utc=now_iso,
            account_override=acct,
        )
    )
    assert r_spread.approved is False
    assert r_spread.rejection.blocking_rule_id == "R06"

    # 3. Duplicate signal idempotency -> first passes, second blocked by R04
    req_ok = RiskValidationRequest(
        trade_intent_id="stress_dup_1",
        account_context="PAPER",
        symbol="EURUSD",
        direction="BUY",
        entry_price=1.0801,
        stop_loss=1.0781,
        take_profit=1.0841,
        bid=1.0800,
        ask=1.0801,
        quote_timestamp_utc=now_iso,
        account_override=acct,
    )
    r1 = eng.validate_trade_intent(req_ok)
    assert r1.approved is True
    r2 = eng.validate_trade_intent(req_ok)
    assert r2.approved is False
    assert r2.rejection.blocking_rule_id == "R04"

    # 4. Global Emergency Stop -> R01 blocked
    eng.kill_switch.global_emergency_stop = True
    r_ks = eng.validate_trade_intent(
        req_ok.model_copy(update={"trade_intent_id": "stress_ks_after"})
    )
    assert r_ks.approved is False
    assert r_ks.rejection.blocking_rule_id == "R01"


@pytest.mark.asyncio
async def test_stress_redis_unavailable_graceful_fallback() -> None:
    rs = RedisStore(url="redis://127.0.0.1:6399/0", enabled=False)
    await rs.connect()
    assert rs.client is None
    assert await rs.set_json("k", {"a": 1}) is False

"""Cycle 11: Multi-Pair Forex Discovery, Suffix Resolution, MTF Validation & Risk Tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.autonomous.forex_scanner import DEFAULT_FOREX_WATCHLIST, MultiPairForexScanner
from app.autonomous.forward_monitor import FROZEN_SHA256, ForwardTestMonitor
from app.market_data.models import InstrumentCategory, NormalizedSymbol
from app.research.data_manager import HistoricalDataManager
from app.risk.engine import IndependentRiskEngine
from app.risk.models import (
    KillSwitchState,
    RiskAccountSnapshot,
    RiskSettings,
    RiskValidationRequest,
)


def test_multi_pair_suffix_resolution_missing_and_disabled_symbols() -> None:
    scanner = MultiPairForexScanner(watchlist=["EURUSD", "GBPUSD", "USDJPY", "NOPEUSD"])
    now_ep = datetime.now(UTC).timestamp()
    stale_ep = (datetime.now(UTC) - timedelta(seconds=600)).timestamp()

    fake_mt5 = SimpleNamespace(
        is_connected=True,
        symbols_get=lambda: [
            SimpleNamespace(name="EURUSD.m"),
            SimpleNamespace(name="GBPUSD.pro"),
            SimpleNamespace(name="USDJPY_i"),
        ],
        get_timeframe_constant=lambda name: 1,
        symbol_info=lambda sym: SimpleNamespace(
            trade_mode=4 if sym != "USDJPY_i" else 0,
            spread=3,
            trade_contract_size=100_000.0,
            trade_tick_size=0.00001,
            trade_tick_value=1.0,
        ),
        symbol_info_tick=lambda sym: SimpleNamespace(
            bid=1.0800,
            ask=1.0803,
            time=now_ep if sym == "EURUSD.m" else stale_ep,
        ),
        copy_rates_from_pos=lambda sym, tc, pos, cnt: [{"time": int(now_ep)}] * (50 if sym == "EURUSD.m" else 10),
    )

    res = scanner.scan_live_pairs(fake_mt5)
    assert res["mt5_connected"] is True
    assert res["watchlist_count"] == 4
    assert res["supported_count"] == 2  # EURUSD.m & GBPUSDpro (USDJPY_i disabled, NOPEUSD missing)
    assert res["market_open_count"] == 1  # Only EURUSD.m has fresh tick

    by_sym = {p["internal_symbol"]: p for p in res["pairs"]}
    assert by_sym["EURUSD"]["broker_symbol"] == "EURUSD.m"
    assert by_sym["EURUSD"]["market_open"] is True
    assert by_sym["GBPUSD"]["broker_symbol"] == "GBPUSD.pro"
    assert by_sym["GBPUSD"]["market_open"] is False
    assert by_sym["USDJPY"]["tradable"] is False
    assert by_sym["NOPEUSD"]["available"] is False


def test_multi_pair_correlated_currency_exposure_and_frozen_hash(tmp_path) -> None:
    assert ForwardTestMonitor.compute_frozen_sha256() == FROZEN_SHA256
    assert len(DEFAULT_FOREX_WATCHLIST) == 15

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
    fake_md = SimpleNamespace(symbols=SimpleNamespace(get_symbol=lambda s: meta), mt5=None)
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
        max_currency_exposure_pct=35.0,
        max_total_exposure_pct=50.0,
        news_blackout_enabled=False,
    )
    eng.kill_switch = KillSwitchState(global_emergency_stop=False, global_trading_enabled=True)

    # Account with existing heavy EUR exposure (0.4 lots on $10,000 = $40k notional = 400% > 35% cap)
    acct = RiskAccountSnapshot(
        account_context="PAPER",
        account_id="c11_corr",
        currency="USD",
        balance=10_000.0,
        equity=10_000.0,
        free_margin=8_000.0,
        used_margin=2_000.0,
        open_positions=[{"symbol": "EURGBP", "direction": "BUY", "volume": 5.0, "entry_price": 0.84, "contract_size": 100_000.0}],
    )
    res = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="c11_eur_corr",
            account_context="PAPER",
            symbol="EURUSD",
            direction="BUY",
            entry_price=1.0801,
            stop_loss=1.0771,
            take_profit=1.0861,
            bid=1.0800,
            ask=1.0801,
            quote_timestamp_utc=datetime.now(UTC).isoformat(),
            account_override=acct,
        )
    )
    assert res.approved is False
    assert res.rejection.blocking_rule_id in ("R22", "R23")

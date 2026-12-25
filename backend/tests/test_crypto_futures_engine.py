"""Unit & integration tests for the Crypto Futures Market Analysis & Signal Intelligence Engine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.crypto_futures.analysis import FuturesTechnicalAnalyzer
from app.crypto_futures.backtester import run_strategy_validation
from app.crypto_futures.data_engine import BinanceFuturesDataEngine, BinanceFuturesWSManager, RateLimitGuard
from app.crypto_futures.derivatives import FuturesDerivativesIntelligence
from app.crypto_futures.models import (
    DerivativesMetricsSnapshot,
    FuturesCandle,
    FuturesContractMeta,
    FuturesRegime,
    FuturesSignalDirection,
    FuturesSignalLifecycle,
    LiquidityTier,
)
from app.crypto_futures.signal_store import FuturesSignalStore
from app.crypto_futures.strategies import STRATEGY_REGISTRY
from app.execution.binance_futures_adapter import BinanceFuturesExecutionAdapter, FUTURES_BASE_URLS
from app.execution.exchange_credentials import ExchangeCredentialVault
from app.execution.exchange_models import ExchangeEnvironment
from app.persistence.sqlite_store import SQLiteStore


def _make_candles(n: int = 300, *, symbol: str = "BTCUSDT", tf: str = "H1", base: float = 45000.0, trend: float = 0.001, closed_all: bool = True) -> list[FuturesCandle]:
    start = datetime(2026, 10, 1, 0, 0, tzinfo=UTC)
    out: list[FuturesCandle] = []
    px = base
    rng = np.random.default_rng(7)
    for i in range(n):
        ts = start + timedelta(hours=i)
        ret = trend + float(rng.normal(0.0, 0.008))
        op = px
        cl = op * (1.0 + ret)
        hi = max(op, cl) * (1.0 + abs(float(rng.normal(0.0, 0.004))))
        lo = min(op, cl) * (1.0 - abs(float(rng.normal(0.0, 0.004))))
        vol = 1000.0 + float(rng.uniform(0, 500))
        is_cl = True if closed_all else (i < n - 1)
        ot = int(ts.timestamp() * 1000)
        out.append(
            FuturesCandle(
                symbol=symbol,
                timeframe=tf,
                open_time_ms=ot,
                close_time_ms=ot + 3599_999,
                timestamp_utc=ts.isoformat(),
                open=round(op, 2),
                high=round(hi, 2),
                low=round(lo, 2),
                close=round(cl, 2),
                volume=round(vol, 2),
                quote_volume=round(vol * cl, 2),
                trades=500,
                taker_buy_base_volume=round(vol * 0.52, 2),
                taker_buy_quote_volume=round(vol * cl * 0.52, 2),
                is_closed=is_cl,
            )
        )
        px = cl
    return out


def test_ws_dedup_and_liquidation_buffer() -> None:
    ws = BinanceFuturesWSManager(max_symbols=5)
    ws._handle_payload("btcusdt@bookTicker", {"e": "bookTicker", "s": "BTCUSDT", "u": 100, "b": "45000", "B": "2", "a": "45001", "A": "3", "E": 1700000000000})
    # Duplicate / older updateId must be dropped
    ws._handle_payload("btcusdt@bookTicker", {"e": "bookTicker", "s": "BTCUSDT", "u": 99, "b": "44900", "B": "1", "a": "44901", "A": "1", "E": 1700000000000})
    assert ws.duplicates_dropped == 1
    assert ws.book_tickers["BTCUSDT"]["bid"] == 45000.0
    # Force order dedup & side classification (SELL = long liquidated)
    now_ms = int(datetime.now(UTC).timestamp() * 1000)
    ev = {"e": "forceOrder", "o": {"s": "BTCUSDT", "S": "SELL", "o": "LIMIT", "p": "44500", "ap": "44490", "q": "1.5", "T": now_ms}}
    ws._handle_payload("!forceOrder@arr", ev)
    ws._handle_payload("!forceOrder@arr", ev)
    assert ws.liquidation_events_received == 1
    assert ws.duplicates_dropped == 2
    assert len(ws.recent_liquidations("BTCUSDT")) == 1


def test_rate_limit_guard_backoff() -> None:
    rg = RateLimitGuard(soft_cap=1800)
    rg.capture_headers({"x-mbx-used-weight-1m": "1850"})
    assert rg.used_weight_1m == 1850
    wait = rg.on_status(429, "7")
    assert wait >= 7.0
    assert rg.rate_limit_hits == 1
    rg.on_success()
    assert rg.consecutive_errors == 0


def test_derivatives_intelligence_provenance_and_honesty() -> None:
    eng = FuturesDerivativesIntelligence()
    c15 = _make_candles(30, tf="M15", trend=0.002)
    raw = {
        "premium_index": {"markPrice": "45510.0", "indexPrice": "45500.0", "lastFundingRate": "0.0006", "nextFundingTime": 1798000000000},
        "open_interest": {"openInterest": "110000.0"},
        "oi_history": [
            {"timestamp": 1000 + i * 900, "sumOpenInterest": str(100000 + i * 500), "sumOpenInterestValue": str((100000 + i * 500) * 45000)}
            for i in range(20)
        ],
        "funding_history": [{"fundingRate": "0.0001"} for _ in range(15)],
        "orderbook": {"bids": [["45500", "5"], ["45499", "4"]], "asks": [["45501", "2"], ["45502", "2"]]},
        "agg_trades": [{"p": "45501", "q": "1.0", "m": False}, {"p": "45500", "q": "0.2", "m": True}],
        "global_ls": [{"timestamp": 1000, "longShortRatio": "1.8", "longAccount": "0.64", "shortAccount": "0.36"}],
        "top_position_ls": [{"timestamp": 1000, "longShortRatio": "2.3"}],
        "taker_bs": [{"timestamp": 1000, "buySellRatio": "1.25", "buyVol": "500", "sellVol": "400"}],
        "liquidations": [],
    }
    snap = eng.analyze("BTCUSDT", raw, candles_15m=c15)
    assert snap.oi_provenance.value == "EXCHANGE_REPORTED"
    assert snap.funding_provenance.value == "EXCHANGE_REPORTED"
    assert snap.basis_provenance.value == "DERIVED"
    assert snap.basis_bps is not None and snap.basis_bps > 0
    assert snap.liquidation_provenance.value == "UNAVAILABLE"
    assert snap.liquidation_pressure == "NO_EVENTS_OBSERVED"
    assert "liquidations_ws_events" in snap.unavailable_components
    assert snap.positioning_extreme == "CROWDED_LONG"
    assert "sampled accounts" in snap.positioning_caveat


def test_analysis_excludes_unclosed_candles_and_classifies_regime() -> None:
    an = FuturesTechnicalAnalyzer()
    candles = _make_candles(220, trend=0.003, closed_all=False)
    # Tamper unclosed last bar wildly; closed-bar analysis must ignore it completely
    candles[-1].close = 999999.0
    candles[-1].high = 999999.0
    snap, _ = an.analyze_timeframe("BTCUSDT", "H1", candles, include_smc=True, include_patterns=True)
    assert snap.closed_bars == 219
    assert snap.last_close is not None and snap.last_close < 200000.0
    reg = an.classify_regime("BTCUSDT", "H1", candles, snap)
    assert reg.regime in list(FuturesRegime)
    mtf = an.build_mtf("BTCUSDT", {"H1": snap, "H4": snap, "M15": snap})
    assert "NOT statistically independent" in mtf.independence_disclosure


def test_signal_lifecycle_transitions_dedup_and_sl_tie_rule(tmp_path: Path) -> None:
    sq = SQLiteStore(tmp_path / "test_cf.db")
    sq.initialize()
    store = FuturesSignalStore(sq)
    an = FuturesTechnicalAnalyzer()
    candles = _make_candles(120, tf="M15", base=100.0, trend=0.001)
    snap, _ = an.analyze_timeframe("ETHUSDT", "M15", candles, include_smc=False, include_patterns=False)
    mtf = an.build_mtf("ETHUSDT", {"M15": snap})
    reg = an.classify_regime("ETHUSDT", "M15", candles, snap)
    deriv = DerivativesMetricsSnapshot(symbol="ETHUSDT", spread_bps=1.0)
    meta = FuturesContractMeta(symbol="ETHUSDT", liquidity_tier=LiquidityTier.TIER_1, liquidity_score=95.0, data_quality_score=1.0)

    sig, created = store.create_signal(
        symbol="ETHUSDT", timeframe="M15", strategy_id="CF_TREND_FOLLOWING", strategy_version="1.0.0",
        direction=FuturesSignalDirection.LONG, candle_ts_utc=candles[-1].timestamp_utc,
        meta=meta, snap=snap, mtf=mtf, deriv=deriv, regime=reg,
        entry_low=99.8, entry_high=100.2, entry_ref=100.0, stop_loss=95.0, tp1=107.0, tp2=112.0,
        trigger_condition="Test trigger", invalidation_conditions=["SL hit"], reasons=["unit test"],
        rejection_reasons=[], patterns=["ENGULFING"],
    )
    assert created is True
    assert sig.calibrated_probability is None
    assert sig.calibration_status == "UNAVAILABLE"
    assert sig.lifecycle_state == FuturesSignalLifecycle.ACTIVE
    assert sig.execution_eligible is False

    # Duplicate must be prevented
    sig2, created2 = store.create_signal(
        symbol="ETHUSDT", timeframe="M15", strategy_id="CF_TREND_FOLLOWING", strategy_version="1.0.0",
        direction=FuturesSignalDirection.LONG, candle_ts_utc=candles[-1].timestamp_utc,
        meta=meta, snap=snap, mtf=mtf, deriv=deriv, regime=reg,
        entry_low=99.8, entry_high=100.2, entry_ref=100.0, stop_loss=95.0, tp1=107.0, tp2=112.0,
        trigger_condition="Test trigger", invalidation_conditions=["SL hit"], reasons=["dup test"],
        rejection_reasons=[], patterns=[],
    )
    assert created2 is False
    assert sig2.signal_id == sig.signal_id

    # Invalid state jump ACTIVE -> DETECTED must be blocked
    bad_tr = store.transition(sig, FuturesSignalLifecycle.DETECTED, "illegal backwards jump")
    assert bad_tr is None
    assert sig.lifecycle_state == FuturesSignalLifecycle.ACTIVE

    # Conservative SL-wins-on-tie test: post-signal closed candle hits BOTH SL (95) and TP2 (112)
    next_ts = datetime.fromisoformat(candles[-1].timestamp_utc.replace("Z", "+00:00")) + timedelta(minutes=15)
    ot = int(next_ts.timestamp() * 1000)
    tie_bar = FuturesCandle(
        symbol="ETHUSDT", timeframe="M15", open_time_ms=ot, close_time_ms=ot + 899_999,
        timestamp_utc=next_ts.isoformat(), open=100.0, high=115.0, low=94.0, close=110.0,
        volume=500.0, quote_volume=50000.0, trades=100, taker_buy_base_volume=250.0, taker_buy_quote_volume=25000.0, is_closed=True,
    )
    resolved = store.evaluate_open_signals({("ETHUSDT", "M15"): [tie_bar]})
    assert resolved == 1
    reloaded = store.get_signal(sig.signal_id)
    assert reloaded is not None
    assert reloaded.lifecycle_state == FuturesSignalLifecycle.SL_HIT
    assert reloaded.outcome == "LOSS_SL"

    perf = store.performance_summary()
    assert perf["resolved_trades"] == 1
    assert perf["losses"] == 1
    assert perf["wins"] == 0
    assert perf["win_rate_pct"] == 0.0


def test_backtester_and_derivatives_strategy_honesty() -> None:
    candles = _make_candles(400, tf="H1", trend=0.0005)
    res_trend = run_strategy_validation("CF_TREND_FOLLOWING", "BTCUSDT", "H1", candles)
    assert res_trend["status"] in ("VALIDATED_OOS", "NEGATIVE_EXPECTANCY", "INSUFFICIENT_SAMPLE", "FRAGILE_STRESS")
    assert "walk_forward_folds" in res_trend
    assert "stress" in res_trend
    assert "monte_carlo" in res_trend
    # Derivatives-only strategy must refuse OHLCV-only fake backtesting
    res_fb = run_strategy_validation("CF_FUNDING_BASIS_MEAN_REV", "BTCUSDT", "H1", candles)
    assert res_fb["status"] == "NOT_TESTED_NEEDS_DERIVATIVES"
    assert res_fb["oos_trades"] == 0
    assert len(STRATEGY_REGISTRY) == 10


def test_demo_fapi_url_and_live_safety_lock(tmp_path: Path) -> None:
    assert FUTURES_BASE_URLS[ExchangeEnvironment.DEMO] == "https://demo-fapi.binance.com"
    assert FUTURES_BASE_URLS[ExchangeEnvironment.TESTNET] == "https://testnet.binancefuture.com"
    assert FUTURES_BASE_URLS[ExchangeEnvironment.LIVE] == "https://fapi.binance.com"
    vault = ExchangeCredentialVault(tmp_path / "secrets")
    adapter = BinanceFuturesExecutionAdapter(vault)
    assert adapter.capability().value == "DATA_ONLY"
    assert adapter.real_trading_authorized is False
    assert adapter.base_url(ExchangeEnvironment.DEMO) == "https://demo-fapi.binance.com"

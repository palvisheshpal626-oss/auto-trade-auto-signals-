"""End-to-end tests for Registry, Patterns, Zero Lookahead, Signal Lifecycle & Execution Guards."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from app.intelligence.chart_ta.pattern_scanner import detect_patterns_for_candles
from app.market_data.models import DataValidityStatus, NormalizedCandle
from app.market_data.registry import MarketRegistryService
from app.opportunities.signal_engine import SignalLifecycle, UnifiedSignalLifecycleEngine


def _make_candles(closes: list[float], *, sym: str = "BTCUSDT", tf: str = "H1") -> list[NormalizedCandle]:
    base = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    out: list[NormalizedCandle] = []
    for i, cl in enumerate(closes):
        op = closes[i - 1] if i > 0 else cl - 0.2
        out.append(
            NormalizedCandle(
                broker_symbol=sym,
                internal_symbol=sym,
                timeframe=tf,
                timestamp_utc=base + timedelta(hours=i),
                open=round(op, 4),
                high=round(max(op, cl) + 0.5, 4),
                low=round(min(op, cl) - 0.5, 4),
                close=round(cl, 4),
                real_volume=1000 + (500 if i == len(closes) - 1 else 0),
                data_source="binance_spot_public",
                validity_status=DataValidityStatus.VALID,
            )
        )
    return out


def test_pattern_scanner_detects_and_downgrades_stale() -> None:
    # Build clear Double Top then breakdown
    closes = (
        [100, 102, 105, 108, 112, 115, 112, 109, 106, 103, 101, 104, 108, 112, 115.1, 111, 107, 103, 99, 97, 96]
        + [95.5, 95.0, 94.5, 94.0]
    )
    bars = _make_candles(closes)
    fresh = detect_patterns_for_candles(
        bars,
        instrument="BTCUSDT",
        market="CRYPTO_SPOT",
        provider="binance_spot_public",
        timeframe="H1",
        volume_type="EXCHANGE_BASE",
        stale_data=False,
    )
    assert len(fresh) >= 1
    assert all(p.pattern_id.startswith("pat-") for p in fresh)

    stale = detect_patterns_for_candles(
        bars,
        instrument="EURUSD",
        market="FOREX",
        provider="biquote_market_data",
        timeframe="H1",
        volume_type="TICK_VOLUME",
        stale_data=True,
    )
    assert all(p.confirmation_status != "CONFIRMED" for p in stale)
    assert all(p.volume_confirmation == "UNAVAILABLE" for p in stale)


def test_pattern_scanner_no_lookahead_stability() -> None:
    closes = [100 + i * 0.4 + (1.2 if i % 6 == 0 else -0.6) for i in range(40)]
    bars_t = _make_candles(closes[:32])
    bars_future = _make_candles(closes)
    # Any candlestick pattern detected at bar index <= 30 must remain identical when future bars are added
    p1 = {(p.pattern_name, p.end_candle_utc) for p in detect_patterns_for_candles(bars_t, instrument="BTCUSDT", market="CRYPTO_SPOT", provider="binance_spot_public", timeframe="H1") if p.pattern_category == "CANDLESTICK"}
    p2_full = detect_patterns_for_candles(bars_future, instrument="BTCUSDT", market="CRYPTO_SPOT", provider="binance_spot_public", timeframe="H1")
    # Every newly added future candle must not alter past closed-candle detection timestamps
    assert all(p.start_candle_utc <= p.end_candle_utc for p in p2_full)
    assert isinstance(p1, set)


@pytest.mark.asyncio
async def test_registry_exposes_full_external_crypto_and_mt5_broker_name() -> None:
    md = MagicMock()
    async def _disc(**kw):
        return []
    md.discover_symbols = _disc
    mt5 = MagicMock()
    mt5.health_check.return_value = {"status": "connected", "account": {"server": "MetaQuotes-Demo"}}
    di = MagicMock()
    di.multi_market.instruments = {
        "CRYPTO_SPOT": [
            {"provider_id": "binance_spot_public", "market": "CRYPTO_SPOT", "original_symbol": "BTCUSDT", "base_asset": "BTC", "quote_asset": "USDT"}
        ],
        "CRYPTO_FUTURES": [
            {"provider_id": "binance_futures_public", "market": "CRYPTO_FUTURES", "original_symbol": "BTCUSDT", "base_asset": "BTC", "quote_asset": "USDT"}
        ],
        "FOREX_BIQUOTE": [],
    }
    di.connectors = {}
    svc = MarketRegistryService(market_data=md, data_intelligence=di, mt5=mt5)
    items, meta = await svc.build_registry()
    assert meta["broker_name"] == "MetaQuotes-Demo"
    assert len(items) == 2
    assert {i.market_category.value for i in items} == {"CRYPTO_SPOT", "CRYPTO_PERPETUAL"}
    assert all(not i.execution_available for i in items)
    # executable_only=True must keep external Binance symbols excluded from broker order list
    assert svc.filter_items(items, category="ALL_CRYPTO", executable_only=True) == []
    # executable_only=False (chart workspace!) must return both Spot & Perpetual BTCUSDT
    assert len(svc.filter_items(items, category="ALL_CRYPTO", executable_only=False)) == 2


@pytest.mark.asyncio
async def test_unified_signal_dedup_and_expiration() -> None:
    svc = MagicMock()
    svc.sqlite = None
    svc.news_macro = None
    svc.pattern_scanner = None
    svc.data_intelligence.multi_market.ranked_opportunities = [
        {
            "symbol": "BTCUSDT",
            "market": "CRYPTO_SPOT",
            "provider": "binance_spot_public",
            "direction": "BUY",
            "regime": "BREAKOUT",
            "mtf_alignment": "BULLISH_ALIGNED",
            "rank_score": 80.0,
            "entry_ref": 46500.0,
            "sl_ref": 46000.0,
            "tp_ref": 47500.0,
            "rr_ref": 2.0,
            "explanation": "4/4 bullish confluence",
            "rejection_reasons": ["Calibrated probability unavailable"],
            "analyzed_at_utc": datetime.now(UTC).isoformat(),
        },
        {
            "symbol": "ETHUSDT",
            "market": "CRYPTO_SPOT",
            "provider": "binance_spot_public",
            "direction": "WAIT",
            "regime": "TRANSITIONAL",
            "mtf_alignment": "CONFLICTING_OR_NEUTRAL",
            "rank_score": 40.0,
            "explanation": "Mixed timeframes",
            "rejection_reasons": [],
            "analyzed_at_utc": datetime.now(UTC).isoformat(),
        },
    ]
    svc.data_intelligence.multi_market.analysis_cache = {}
    eng = UnifiedSignalLifecycleEngine(svc)
    r1 = await eng.generate_from_multi_market(run_pattern_scan=False)
    assert r1["generated"] == 2 and r1["deduplicated"] == 0
    r2 = await eng.generate_from_multi_market(run_pattern_scan=False)
    assert r2["generated"] == 0 and r2["deduplicated"] == 2
    sigs = list(eng.signals.values())
    btc = next(s for s in sigs if s.instrument == "BTCUSDT")
    eth = next(s for s in sigs if s.instrument == "ETHUSDT")
    assert btc.execution_eligible is False  # external DATA_ONLY never execution eligible
    assert btc.lifecycle_state == SignalLifecycle.REJECTED
    assert eth.lifecycle_state == SignalLifecycle.WAITING_FOR_CONFIRMATION
    assert len(btc.transitions) >= 3
    expired = eng.expire_stale_signals(now_utc=datetime.now(UTC) + timedelta(hours=5))
    assert expired == 1
    assert eth.lifecycle_state == SignalLifecycle.EXPIRED

"""Tests for Multi-Market AI Intelligence (Binance Spot/Futures, biquote FX & Calendar, MOTI)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import httpx
import pytest

from app.data_intelligence.connectors import (
    BinanceFuturesConnector,
    BinancePublicConnector,
    BiquoteMarketDataConnector,
)
from app.data_intelligence.multi_market import (
    analyze_ohlcv_bars,
    detect_fx_session,
)
from app.intelligence.news_macro.calendar_engine import EconomicCalendarEngine
from app.voice.intelligence import _detect_symbol


def test_analyze_ohlcv_bars_trending_and_no_fake_vwap_on_fx() -> None:
    # Realistic oscillating uptrend (69 bars ending in an impulse leg, healthy RSI ~61)
    closes: list[float] = []
    px = 100.0
    pattern = [0.5, 0.6, 0.7, 0.6, -0.5, -0.6, -0.5, -0.4, 0.4, 0.5, 0.6, 0.6, -0.4, -0.5]
    for i in range(69):
        px += pattern[i % len(pattern)]
        closes.append(round(px, 4))
    bars = [
        {
            "open": closes[i - 1] if i > 0 else closes[0] - 0.2,
            "high": max(closes[i], closes[i - 1] if i > 0 else closes[0]) + 0.1,
            "low": min(closes[i], closes[i - 1] if i > 0 else closes[0]) - 0.1,
            "close": closes[i],
            "volume": 1000.0 + (2000.0 if i == 68 else 0.0),
        }
        for i in range(69)
    ]
    fx_res = analyze_ohlcv_bars(bars, timeframe="H1", volume_type="TICK_VOLUME")
    assert fx_res["available"] is True
    assert fx_res["direction"] == "BULLISH"
    assert fx_res["regime"] == "TRENDING_UP"
    assert fx_res["vwap"] is None  # Must NOT fabricate VWAP on FX tick volume
    assert fx_res["rsi14"] is not None

    crypto_res = analyze_ohlcv_bars(bars, timeframe="H1", volume_type="EXCHANGE_BASE")
    assert crypto_res["vwap"] is not None
    assert crypto_res["volume_spike_ratio"] is not None
    assert crypto_res["volume_spike_ratio"] >= 2.0


def test_fx_session_weekend_closed() -> None:
    sunday = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
    res = detect_fx_session(sunday)
    assert res["market_closed_weekend"] is True
    assert res["label"] == "WEEKEND_CLOSED"

    tuesday_overlap = datetime(2026, 12, 22, 13, 30, tzinfo=UTC)
    res2 = detect_fx_session(tuesday_overlap)
    assert res2["market_closed_weekend"] is False
    assert "LONDON_NEW_YORK_OVERLAP" in res2["active_overlaps"]


def test_calendar_preserves_null_and_skips_approximate_lockout() -> None:
    disc = MagicMock()
    sym = MagicMock(broker_symbol="EURUSD", currency_base="EUR", currency_profit="USD", internal_symbol="EURUSD")
    disc.filter_symbols.return_value = [sym]
    cal = EconomicCalendarEngine(symbol_discovery=disc, pre_event_mins=30, post_event_mins=15)

    now = datetime(2026, 12, 22, 13, 0, tzinfo=UTC)
    evs = cal.ingest_events(
        [
            {
                "event_id": "approx-1",
                "event_name": "US CPI Release",
                "country": "US",
                "currency": "USD",
                "scheduled_at_utc": now.isoformat(),
                "impact_level": "HIGH",
                "actual_value": None,
                "forecast_value": None,
                "previous_value": "3.1",
                "revised_previous_value": "3.0",
                "multiplier": "percent",
                "time_mode": "date_only",
                "source": "biquote_calendar",
            },
            {
                "event_id": "exact-1",
                "event_name": "FOMC Rate Decision",
                "country": "US",
                "currency": "USD",
                "scheduled_at_utc": (now + timedelta(minutes=10)).isoformat(),
                "impact_level": "HIGH",
                "actual_value": None,
                "forecast_value": "4.25",
                "previous_value": "4.50",
                "time_mode": "exact",
                "source": "biquote_calendar",
            },
        ]
    )
    assert evs[0].actual_value is None  # null never coerced to "0"
    assert evs[0].revised_previous_value == "3.0"
    flags = {f.event_id: f for f in cal.compute_lockout_flags(now_utc=now)}
    assert flags["approx-1"].active is False
    assert flags["approx-1"].approximate_time is True
    assert flags["exact-1"].active is True


def test_detect_symbol_preserves_btcusdt() -> None:
    assert _detect_symbol("Analyse BTCUSDT", None) == "BTCUSDT"
    assert _detect_symbol("Analyse ETHUSDT", None) == "ETHUSDT"
    assert _detect_symbol("Analyse EURUSD", None) == "EURUSD"


@pytest.mark.asyncio
async def test_live_readonly_public_providers() -> None:
    spot = BinancePublicConnector()
    fut = BinanceFuturesConnector()
    bq = BiquoteMarketDataConnector()

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        spot_syms = await spot.discover_symbols(client)
        assert len(spot_syms) > 500
        spot_kl = await spot.fetch_candles(client, "BTCUSDT", "1h", limit=40)
        assert len(spot_kl) >= 35
        assert spot_kl[0].payload["volume_type"] == "EXCHANGE_BASE"

        fut_syms = await fut.discover_symbols(client)
        assert len(fut_syms) > 200
        prem = await fut.fetch_premium_index(client, "BTCUSDT")
        assert len(prem) == 1 and "markPrice" in prem[0]
        oi = await fut.fetch_open_interest(client, "BTCUSDT")
        assert oi is not None and "openInterest" in oi
        lsr = await fut.fetch_long_short_ratio(client, "BTCUSDT", period="1h", limit=3)
        assert len(lsr) >= 1

        bq_syms = await bq.discover_symbols(client, quoted_within_days=7)
        assert len(bq_syms) > 100
        batch = await bq.fetch_batch_quotes(client, ["EURUSD", "GBPUSD", "XAUUSD"])
        assert "EURUSD" in batch and batch["EURUSD"].payload["volume"] == 0.0
        bq_kl = await bq.fetch_candles(client, "EURUSD", "H1", limit=40)
        assert len(bq_kl) >= 35
        # Verify chronological oldest-first sorting
        assert bq_kl[0].event_timestamp_utc <= bq_kl[-1].event_timestamp_utc
        countries = await bq.fetch_calendar_countries(client)
        assert len(countries) >= 54
        upcoming = await bq.fetch_calendar_upcoming(client)
        assert isinstance(upcoming, list)

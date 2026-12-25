"""Phase 17 unit & integration tests for M02 multi-provider autonomous market intelligence."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.data_intelligence.multi_market import MultiMarketIntelligenceEngine
from app.intelligence.chart_ta.indicators import IndicatorEngine
from app.intelligence.chart_ta.pattern_scanner import MultiMarketPatternScanner, PatternDetectionRecord
from app.market_data.models import DataValidityStatus, NormalizedCandle
from app.opportunities.signal_engine import UnifiedSignalLifecycleEngine
from app.persistence.sqlite_store import SQLiteStore
from app.scanner.engine import MultiMarketScannerEngine
from app.scanner.persistence import M02PersistenceStore
from app.voice.intelligence import VoiceIntelligenceService


def _make_candles(symbol: str, tf: str, provider: str, count: int, base: float, vol: int, real_vol: bool) -> list[NormalizedCandle]:
    now = datetime(2026, 12, 20, 14, 0, tzinfo=UTC)
    step = timedelta(hours=1) if tf == "H1" else timedelta(minutes=15) if tf == "M15" else timedelta(hours=4) if tf == "H4" else timedelta(days=1)
    out = []
    for i in range(count):
        px = base + i * (base * 0.002)
        out.append(
            NormalizedCandle(
                broker_symbol=symbol,
                internal_symbol=symbol,
                timeframe=tf,
                timestamp_utc=now - step * (count - i),
                open=px,
                high=px * 1.004,
                low=px * 0.997,
                close=px * 1.002,
                tick_volume=0 if real_vol else vol,
                real_volume=vol if real_vol else None,
                data_source=provider,
                validity_status=DataValidityStatus.VALID,
            )
        )
    return out


class _FakeRecord:
    def __init__(self, symbol: str, ts: datetime, payload: dict) -> None:
        self.original_symbol = symbol
        self.normalized_symbol = symbol
        self.event_timestamp_utc = ts
        self.payload = payload
        self.quality_status = "VALID"


def _fake_kline_records(symbol: str, count: int, base: float, vol: float) -> list[_FakeRecord]:
    now = datetime(2026, 12, 20, 14, 0, tzinfo=UTC)
    out = []
    for i in range(count):
        px = base + i * (base * 0.002)
        out.append(
            _FakeRecord(
                symbol=symbol,
                ts=now - timedelta(hours=count - i),
                payload={"open": px, "high": px * 1.004, "low": px * 0.996, "close": px * 1.002, "volume": vol},
            )
        )
    return out


def test_indicator_engine_uses_real_volume_for_exchange_candles() -> None:
    eng = IndicatorEngine()
    bars = _make_candles("BTCUSDT", "H1", "binance_spot_public", 60, 46000.0, 250, real_vol=True)
    res = eng.calculate(bars, "VWAP", {})
    assert res.valid is True
    assert res.latest_value is not None and res.latest_value > 40000.0


@pytest.mark.asyncio
async def test_multi_market_resets_counters_on_exception_and_keeps_prior_opps(tmp_path: Path) -> None:
    sq = SQLiteStore(tmp_path / "test.db")
    sq.initialize()
    fake_spot_conn = MagicMock()
    fake_fut_conn = MagicMock()
    fake_bq_conn = MagicMock()
    di = SimpleNamespace(
        scanner=None,
        _all_sources=lambda: [],
        connectors={
            "binance_spot_public": fake_spot_conn,
            "binance_futures_public": fake_fut_conn,
            "biquote_market_data": fake_bq_conn,
        },
    )
    mm = MultiMarketIntelligenceEngine(di, sqlite=sq)
    mm.instruments["CRYPTO_SPOT"] = [{"original_symbol": "BTCUSDT", "quote_asset": "USDT", "provider": "binance_spot_public", "market": "CRYPTO_SPOT"}]
    # Seed prior cycle state simulating Cycle 2 success
    st = mm.group_states["CRYPTO_SPOT"]
    st.total_available = 1393
    st.total_scanned = 80
    st.succeeded = 80
    st.stale = 2
    st.skipped = 1313

    with patch.object(mm.binance_spot, "fetch_24hr_tickers", side_effect=TimeoutError("simulated timeout")):
        after = await mm.scan_crypto_spot(max_batch=80)

    assert after.failed == 1
    assert after.total_scanned == 0
    assert after.succeeded == 0
    assert after.stale == 0
    assert after.skipped == 1393
    assert "TimeoutError" in (after.last_error or "")

    # Verify non-destructive upsert on mm_opportunities
    mm._persist_opportunities([{"opp_id": "opp-spot-btc", "market": "CRYPTO_SPOT", "symbol": "BTCUSDT", "provider": "binance_spot_public", "direction": "WAIT", "rank_score": 55.0}])
    mm._persist_opportunities([{"opp_id": "opp-fut-btc", "market": "CRYPTO_FUTURES", "symbol": "BTCUSDT", "provider": "binance_futures_public", "direction": "WAIT", "rank_score": 60.0}])
    conn = sq._connect()
    try:
        ids = {r[0] for r in conn.execute("SELECT opp_id FROM mm_opportunities;").fetchall()}
    finally:
        conn.close()
    assert ids == {"opp-spot-btc", "opp-fut-btc"}


def test_pattern_scanner_persist_is_non_destructive(tmp_path: Path) -> None:
    sq = SQLiteStore(tmp_path / "test.db")
    sq.initialize()
    svc = SimpleNamespace(sqlite=sq)
    ps = MultiMarketPatternScanner(svc)
    p1 = PatternDetectionRecord(
        pattern_id="pat-1", instrument="BTCUSDT", market="CRYPTO_SPOT", provider="binance_spot_public",
        timeframe="H1", pattern_name="DOUBLE_BOTTOM", pattern_category="REVERSAL", direction="BULLISH",
        detection_timestamp_utc="2026-12-20T14:00:00+00:00", start_candle_utc="2026-12-20T10:00:00+00:00",
        end_candle_utc="2026-12-20T14:00:00+00:00", price_low=46000.0, price_high=46500.0,
        confirmation_status="CONFIRMED", strength=0.8, evidence="test",
    )
    p2 = p1.model_copy(update={"pattern_id": "pat-2", "market": "CRYPTO_FUTURES", "provider": "binance_futures_public"})
    ps._persist([p1])
    ps._persist([p2])
    conn = sq._connect()
    try:
        ids = {r[0] for r in conn.execute("SELECT pattern_id FROM mm_detected_patterns;").fetchall()}
    finally:
        conn.close()
    assert ids == {"pat-1", "pat-2"}


@pytest.mark.asyncio
async def test_m02_multi_provider_separates_spot_futures_and_works_without_mt5(tmp_path: Path) -> None:
    sq = SQLiteStore(tmp_path / "test.db")
    sq.initialize()
    now = datetime.now(UTC)

    fake_redis = SimpleNamespace(set_json=AsyncMock(), publish_event=AsyncMock())
    fake_mt5 = SimpleNamespace(health_check=lambda: {"status": "disconnected"})
    fake_symbols = SimpleNamespace(discover_all=lambda include_hidden=True: [], _catalog={})
    fake_md = SimpleNamespace(mt5=fake_mt5, symbols=fake_symbols, ticks=SimpleNamespace(get_latest_tick=lambda *a, **kw: None), fetch_candles=lambda *a, **kw: {"valid_candles": []})

    scanner = MultiMarketScannerEngine(market_data=fake_md, redis=fake_redis, sqlite=sq)
    sig_eng = UnifiedSignalLifecycleEngine(SimpleNamespace(sqlite=sq))

    fake_spot = SimpleNamespace(
        discover_symbols=AsyncMock(return_value=[{"original_symbol": "BTCUSDT", "quote_asset": "USDT", "market": "CRYPTO_SPOT"}]),
        fetch_quote=AsyncMock(return_value=_FakeRecord("BTCUSDT", now, {"bid": 46200.0, "ask": 46200.1})),
        fetch_candles=AsyncMock(side_effect=lambda *a, **kw: _fake_kline_records("BTCUSDT", 60, 46000.0, 220.0)),
    )
    fake_fut = SimpleNamespace(
        discover_symbols=AsyncMock(return_value=[{"original_symbol": "BTCUSDT", "quote_asset": "USDT", "contract_type": "PERPETUAL", "market": "CRYPTO_FUTURES"}]),
        fetch_quote=AsyncMock(return_value=_FakeRecord("BTCUSDT", now, {"bid": 46215.0, "ask": 46215.1})),
        fetch_candles=AsyncMock(side_effect=lambda *a, **kw: _fake_kline_records("BTCUSDT", 60, 46050.0, 5200.0)),
    )
    fake_mm = SimpleNamespace(
        instruments={"CRYPTO_SPOT": [{"original_symbol": "BTCUSDT", "quote_asset": "USDT", "market": "CRYPTO_SPOT"}], "CRYPTO_FUTURES": [{"original_symbol": "BTCUSDT", "quote_asset": "USDT", "contract_type": "PERPETUAL", "market": "CRYPTO_FUTURES"}], "FOREX_BIQUOTE": []},
        binance_spot=fake_spot,
        binance_futures=fake_fut,
        biquote=SimpleNamespace(discover_symbols=AsyncMock(return_value=[])),
        _ws_prices={},
        ranked_opportunities=[],
        group_states={},
        snapshots={},
    )
    scanner.attach_engines(data_intelligence=SimpleNamespace(multi_market=fake_mm), signal_engine=sig_eng)

    res = await scanner.run_multi_provider_analysis(
        providers=["binance_spot_public", "binance_futures_public", "mt5_broker_terminal"],
        timeframes=("M15", "H1"),
        max_per_provider=2,
    )
    assert len(res["cycles"]) == 3
    by_p = {c["provider_id"]: c for c in res["cycles"]}
    assert by_p["binance_spot_public"]["ta_analyzed_count"] == 1
    assert by_p["binance_futures_public"]["ta_analyzed_count"] == 1
    assert by_p["mt5_broker_terminal"]["discovered_count"] == 0
    assert "disconnected" in (by_p["mt5_broker_terminal"]["error"] or "").lower()

    # Ensure Spot and Futures stay strictly separated
    spot_snap = scanner.get_symbol_snapshot("BTCUSDT", provider="binance_spot_public")
    fut_snap = scanner.get_symbol_snapshot("BTCUSDT", provider="binance_futures_public")
    assert spot_snap is not None and fut_snap is not None
    assert spot_snap.bid == 46200.0 and fut_snap.bid == 46215.0
    assert spot_snap.volume_type == "EXCHANGE_BASE"
    assert fut_snap.volume_type == "EXCHANGE_FUTURES_CONTRACTS"
    assert spot_snap.indicators_summary.get("VWAP") is not None
    assert spot_snap.signal_id != fut_snap.signal_id
    assert spot_snap.execution_eligible is False

    # Restart hydration test: brand-new engine reads persisted SQLite cycles & analyses
    scanner2 = MultiMarketScannerEngine(market_data=fake_md, redis=fake_redis, sqlite=sq)
    scanner2._hydrate_persisted_state()
    assert scanner2.get_symbol_snapshot("BTCUSDT", provider="binance_spot_public") is not None
    assert scanner2.get_symbol_snapshot("BTCUSDT", provider="binance_futures_public") is not None
    assert scanner2.metrics.ta_analyzed_count == 2

    # Strategy scope rule: Crypto must NOT get VOL_EXPANSION_BREAKOUT
    conn = sq._connect()
    try:
        strats = {r[0] for r in conn.execute("SELECT strategy FROM mm_unified_signals;").fetchall()}
    finally:
        conn.close()
    assert "VOL_EXPANSION_BREAKOUT" not in strats

    # MOTI query answers from SQLite without conflating discovered vs analyzed
    v_eng = VoiceIntelligenceService()
    svc_for_moti = SimpleNamespace(scanner=scanner2, sqlite=sq, data_intelligence=SimpleNamespace(multi_market=fake_mm))
    m_res = await v_eng.handle_query(svc_for_moti, query="How many instruments were analyzed in the last cycle?", speak=False)
    assert "2 instruments completed full TA analysis" in (m_res.get("answer") or m_res.get("response_text") or "")

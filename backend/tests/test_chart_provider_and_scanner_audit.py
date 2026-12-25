"""Regression tests for chart provider routing, error propagation, M02 audit, and pattern IDs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.data_intelligence.connectors import (
    BinanceFuturesConnector,
    BinancePublicConnector,
    BiquoteMarketDataConnector,
)
from app.data_intelligence.models import (
    DataClassification,
    NormalizedMarketRecord,
)
from app.intelligence.chart_ta.pattern_scanner import (
    MultiMarketPatternScanner,
    _pat_id,
    detect_patterns_for_candles,
)
from app.market_data.models import (
    DataValidityStatus,
    InstrumentCategory,
    NormalizedCandle,
    NormalizedSymbol,
)
from app.market_data.provider_resolver import (
    ProviderDataError,
    resolve_candles_async,
    resolve_instrument_provider,
)
from app.opportunities.signal_engine import UnifiedSignalLifecycleEngine
from app.persistence.sqlite_store import SQLiteStore
from app.scanner.engine import MultiMarketScannerEngine


def _make_fake_services(
    *,
    mt5_catalog: dict[str, NormalizedSymbol] | None = None,
    spot_syms: list[str] | None = None,
    fut_syms: list[str] | None = None,
    bq_syms: list[tuple[str, str]] | None = None,
    connectors: dict | None = None,
    mt5_connected: bool = False,
    mt5_candles: list[NormalizedCandle] | None = None,
):
    mm = SimpleNamespace(
        instruments={
            "CRYPTO_SPOT": [{"original_symbol": s, "normalized_symbol": s, "market": "CRYPTO_SPOT"} for s in (spot_syms or [])],
            "CRYPTO_FUTURES": [{"original_symbol": s, "normalized_symbol": s, "market": "CRYPTO_FUTURES"} for s in (fut_syms or [])],
            "FOREX_BIQUOTE": [{"original_symbol": s, "normalized_symbol": s, "market": m} for s, m in (bq_syms or [])],
        },
        _ws_prices={},
    )
    di = SimpleNamespace(multi_market=mm, connectors=connectors or {})
    symbols = SimpleNamespace(_catalog=mt5_catalog or {}, get_symbol=lambda s: (mt5_catalog or {}).get(s))
    market_data = SimpleNamespace(
        symbols=symbols,
        fetch_candles=lambda **kw: {
            "valid_candles": list(mt5_candles or []),
            "rejected_candles": [],
            "gaps": [],
        },
    )
    mt5 = SimpleNamespace(
        is_connected=mt5_connected,
        health_check=lambda: {"status": "connected" if mt5_connected else "disconnected"},
    )
    return SimpleNamespace(data_intelligence=di, market_data=market_data, mt5=mt5)


def _norm_sym(sym: str, cat: InstrumentCategory = InstrumentCategory.FOREX) -> NormalizedSymbol:
    return NormalizedSymbol(
        broker_symbol=sym,
        internal_symbol=sym,
        category=cat,
        digits=5,
        point=0.00001,
        tick_size=0.00001,
        tick_value=1.0,
        contract_size=100000.0,
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
        trade_mode=4,
    )


def _bar(ts: datetime, o: float, h: float, l: float, c: float, src: str = "binance_spot_public") -> NormalizedCandle:
    return NormalizedCandle(
        broker_symbol="1INCHUSDT",
        internal_symbol="1INCHUSDT",
        timeframe="M15",
        timestamp_utc=ts,
        open=o,
        high=h,
        low=l,
        close=c,
        tick_volume=0,
        real_volume=100,
        data_source=src,
        validity_status=DataValidityStatus.VALID,
    )


def test_crypto_forex_mt5_provider_resolution() -> None:
    svc = _make_fake_services(
        mt5_catalog={"XAUUSD": _norm_sym("XAUUSD", InstrumentCategory.METALS)},
        spot_syms=["BTCUSDT", "ETHUSDT", "1INCHUSDT"],
        fut_syms=["BTCUSDT", "1INCHUSDT"],
        bq_syms=[("EURUSD", "FOREX"), ("GBPUSD", "FOREX"), ("1INCHUSDT", "CRYPTO")],
    )
    # 1. External Crypto resolves strictly to Binance Spot (never MT5)
    prov, mkt, orig, explicit = resolve_instrument_provider(svc, "1INCHUSDT")
    assert (prov, mkt, orig, explicit) == ("binance_spot_public", "CRYPTO_SPOT", "1INCHUSDT", False)

    # 2. Explicit Futures overrides Spot cleanly
    prov, mkt, orig, explicit = resolve_instrument_provider(
        svc, "BTCUSDT", provider="binance_futures_public", market="CRYPTO_FUTURES"
    )
    assert (prov, mkt, orig, explicit) == ("binance_futures_public", "CRYPTO_FUTURES", "BTCUSDT", True)

    # 3. Forex not in MT5 resolves to biquote.io
    prov, mkt, orig, explicit = resolve_instrument_provider(svc, "EURUSD")
    assert (prov, mkt, orig, explicit) == ("biquote_market_data", "FOREX", "EURUSD", False)

    # 4. MT5 symbol resolves to mt5_broker_terminal
    prov, mkt, orig, explicit = resolve_instrument_provider(svc, "XAUUSD")
    assert (prov, mkt, orig, explicit) == ("mt5_broker_terminal", "MT5_BROKER", "XAUUSD", False)

    # 5. Unsupported explicit provider raises ProviderDataError
    with pytest.raises(ProviderDataError) as ei:
        resolve_instrument_provider(svc, "BTCUSDT", provider="fake_provider")
    assert ei.value.status_code == 422
    assert ei.value.data_state == "SYMBOL_UNSUPPORTED"


@pytest.mark.asyncio
async def test_candle_dedup_sort_gap_and_invalid_ohlc_rejection() -> None:
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    t0 = now - timedelta(minutes=60)
    t1 = now - timedelta(minutes=45)
    t3 = now - timedelta(minutes=15)  # gap: t2 missing!

    def _rec(ts: datetime, o: float, h: float, l: float, c: float) -> NormalizedMarketRecord:
        return NormalizedMarketRecord(
            provider_id="binance_spot_public",
            provider_name="Binance Spot",
            original_symbol="1INCHUSDT",
            normalized_symbol="1INCHUSDT",
            event_timestamp_utc=ts,
            received_timestamp_utc=now,
            data_type="CANDLE",
            classification=DataClassification.ACTUAL_EXCHANGE,
            realtime_status="REALTIME",
            quality_score=1.0,
            quality_status="VALID",
            payload={"open": o, "high": h, "low": l, "close": c, "volume": 500.0, "volume_type": "EXCHANGE_BASE"},
        )

    fake_conn = SimpleNamespace(
        fetch_candles=AsyncMock(
            return_value=[
                _rec(t3, 0.050, 0.052, 0.049, 0.051),
                _rec(t0, 0.049, 0.050, 0.048, 0.0495),
                _rec(t0, 0.049, 0.050, 0.048, 0.0495),  # duplicate!
                _rec(t1, 0.050, 0.045, 0.048, 0.049),   # invalid OHLC (high < open)!
            ]
        )
    )
    svc = _make_fake_services(
        spot_syms=["1INCHUSDT"],
        connectors={"binance_spot_public": fake_conn},
    )
    res = await resolve_candles_async(svc, "1INCHUSDT", "M15", count=50, provider="binance_spot_public")
    assert res["provider"] == "binance_spot_public"
    assert res["valid_count"] == 2  # deduped t0 + t3; invalid t1 rejected
    assert res["rejected_count"] == 1
    assert len(res["gaps"]) == 1  # zero synthetic gap fill
    assert res["candles"][0].timestamp_utc < res["candles"][1].timestamp_utc


@pytest.mark.asyncio
async def test_upstream_http_error_and_mt5_disconnect_not_swallowed() -> None:
    # 1. HTTP 429 on Binance Spot connector raises RuntimeError when raise_on_error=True
    conn = BinancePublicConnector()
    req = httpx.Request("GET", "https://data-api.binance.vision/api/v3/klines")
    mock_client = SimpleNamespace(
        get=AsyncMock(return_value=httpx.Response(429, text="Rate limit exceeded", request=req))
    )
    with pytest.raises(RuntimeError, match="429"):
        await conn.fetch_candles(mock_client, "1INCHUSDT", timeframe="15m", limit=10, raise_on_error=True)

    # 2. Futures & biquote connectors also honor raise_on_error=True
    fconn = BinanceFuturesConnector()
    mock_client_500 = SimpleNamespace(
        get=AsyncMock(return_value=httpx.Response(500, text="Internal Error", request=req))
    )
    with pytest.raises(RuntimeError, match="500"):
        await fconn.fetch_candles(mock_client_500, "BTCUSDT", timeframe="1h", limit=10, raise_on_error=True)

    bq = BiquoteMarketDataConnector()
    with pytest.raises(RuntimeError, match="500"):
        await bq.fetch_candles(mock_client_500, "EURUSD", timeframe="1h", limit=10, raise_on_error=True)

    # 3. Resolver converts upstream failure into ProviderDataError (never 200 [])
    bad_conn = SimpleNamespace(fetch_candles=AsyncMock(side_effect=httpx.ConnectError("Network down")))
    svc = _make_fake_services(spot_syms=["1INCHUSDT"], connectors={"binance_spot_public": bad_conn})
    with pytest.raises(ProviderDataError) as ei:
        await resolve_candles_async(svc, "1INCHUSDT", "M15", count=20, provider="binance_spot_public")
    assert ei.value.status_code == 502
    assert ei.value.data_state == "PROVIDER_DISCONNECTED"

    # 4. biquote W1 unsupported timeframe rejected clearly (422)
    svc_bq = _make_fake_services(bq_syms=[("EURUSD", "FOREX")], connectors={"biquote_market_data": bq})
    with pytest.raises(ProviderDataError) as ei_w1:
        await resolve_candles_async(svc_bq, "EURUSD", "W1", count=20, provider="biquote_market_data")
    assert ei_w1.value.status_code == 422

    # 5. MT5 disconnected returns PROVIDER_DISCONNECTED, never silently routes to biquote
    svc_mt5_off = _make_fake_services(
        mt5_catalog={"XAUUSD": _norm_sym("XAUUSD", InstrumentCategory.METALS)},
        mt5_connected=False,
        mt5_candles=[],
    )
    res_mt5 = await resolve_candles_async(svc_mt5_off, "XAUUSD", "H1", count=20, provider="mt5_broker_terminal")
    assert res_mt5["provider"] == "mt5_broker_terminal"
    assert res_mt5["data_state"] == "PROVIDER_DISCONNECTED"
    assert res_mt5["valid_count"] == 0


@pytest.mark.asyncio
async def test_stale_candle_state_classification() -> None:
    old_ts = datetime.now(UTC) - timedelta(hours=12)
    fake_conn = SimpleNamespace(
        fetch_candles=AsyncMock(
            return_value=[
                NormalizedMarketRecord(
                    provider_id="binance_spot_public",
                    provider_name="Binance Spot",
                    original_symbol="1INCHUSDT",
                    normalized_symbol="1INCHUSDT",
                    event_timestamp_utc=old_ts,
                    received_timestamp_utc=datetime.now(UTC),
                    data_type="CANDLE",
                    classification=DataClassification.ACTUAL_EXCHANGE,
                    realtime_status="REALTIME",
                    quality_score=1.0,
                    quality_status="VALID",
                    payload={"open": 0.05, "high": 0.052, "low": 0.049, "close": 0.051, "volume": 100.0, "volume_type": "EXCHANGE_BASE"},
                )
            ]
        )
    )
    svc = _make_fake_services(spot_syms=["1INCHUSDT"], connectors={"binance_spot_public": fake_conn})
    res = await resolve_candles_async(svc, "1INCHUSDT", "M15", count=10, provider="binance_spot_public")
    assert res["data_state"] == "STALE_DATA"
    assert res["freshness_seconds"] > 3600


@pytest.mark.asyncio
async def test_m02_scanner_separates_stages_and_failure_reasons(tmp_path: Path) -> None:
    sq = SQLiteStore(tmp_path / "scanner.db")
    sq.initialize()
    redis = SimpleNamespace(set_json=AsyncMock(), publish_event=AsyncMock())
    syms = [_norm_sym("EURUSD"), _norm_sym("GBPUSD"), _norm_sym("USDJPY")]
    md_syms = SimpleNamespace(
        discover_all=lambda include_hidden=True: syms,
        get_symbol=lambda s: next((x for x in syms if x.broker_symbol == s), None),
        filter_symbols=lambda **kw: syms,
    )
    md = SimpleNamespace(symbols=md_syms, ticks=SimpleNamespace(get_latest_tick=lambda s, auto_select=False: None))
    scanner = MultiMarketScannerEngine(market_data=md, redis=redis, sqlite=sq)
    scanner.watchlists.initialize()
    ranked = await scanner.run_scan_cycle(refresh_registry=True, preloaded_ticks={})
    ov = scanner.get_overview()
    assert ov.total_discovered == 3
    assert ov.selected_count == 3
    assert ov.total_scanned == 3
    assert ov.data_ok_count == 0
    assert ov.data_failed_count == 3
    # M02 tick-scan does NOT claim chart/TA analysis completed
    assert ov.analysis_completed_count == 0
    assert ov.coverage_funnel["analyzed"] == 0
    assert ov.last_scan_id is not None and ov.last_scan_id.startswith("m02-")
    assert all(s.provider == "mt5_broker_terminal" for s in ranked)
    assert len(scanner._scan_history) == 1


def test_pattern_id_uniqueness_and_sqlite_init_without_rollback_error(tmp_path: Path) -> None:
    id_a = _pat_id("BTCUSDT", "binance_spot_public", "H1", "HAMMER", "2026-12-20T08:00:00+00:00", "2026-12-20T10:00:00+00:00")
    id_b = _pat_id("BTCUSDT", "binance_spot_public", "H1", "HAMMER", "2026-12-20T09:00:00+00:00", "2026-12-20T10:00:00+00:00")
    assert id_a != id_b

    sq = SQLiteStore(tmp_path / "pat_sig.db")
    sq.initialize()
    svc = SimpleNamespace(sqlite=sq)
    ps = MultiMarketPatternScanner(svc)
    ps._ensure_db()
    assert ps._db_ready is True

    se = UnifiedSignalLifecycleEngine(svc)
    se._ensure_db()
    assert se._db_ready is True

    # Stale data downgrades any confirmed pattern to UNCONFIRMED
    base = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
    bars = [_bar(base + timedelta(minutes=15 * i), 1.0 + i * 0.001, 1.005 + i * 0.001, 0.998 + i * 0.001, 1.002 + i * 0.001) for i in range(40)]
    pats = detect_patterns_for_candles(
        bars, instrument="EURUSD", market="FOREX", provider="biquote_market_data", timeframe="M15", stale_data=True
    )
    assert all(p.confirmation_status != "CONFIRMED" for p in pats)

"""Phase 3 M02 Multi-Market Scanner Tests (Mocked Unit/Property/Benchmark + API/WS)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from app.config import Settings
from app.main import create_app
from app.market_data.engine import MarketDataEngine
from app.market_data.models import (
    DataValidityStatus,
    InstrumentCategory,
    NormalizedSymbol,
    NormalizedTick,
)
from app.market_data.normalizer import MarketDataNormalizer
from app.market_data.symbol_discovery import SymbolDiscoveryService
from app.market_data.validator import MarketDataValidator
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.scanner.engine import MultiMarketScannerEngine
from app.scanner.filters import MarketConditionFilter
from app.scanner.models import (
    InstrumentSubCategory,
    RankingWeights,
    ScannerFilterConfig,
    ScannerSnapshot,
    ScannerStatus,
    WatchlistCreate,
    WatchlistUpdate,
)
from app.scanner.ranking import ScannerRankingEngine
from app.scanner.registry import ScannerSymbolRegistry
from app.scanner.watchlist_manager import WatchlistManager
from tests.test_m01_market_data import FakeMT5Service


def _make_symbol(
    broker_symbol: str,
    category: InstrumentCategory = InstrumentCategory.FOREX,
    point: float = 0.00001,
    trade_mode: int = 4,
) -> NormalizedSymbol:
    return NormalizedSymbol(
        broker_symbol=broker_symbol,
        internal_symbol=broker_symbol.split(".")[0].rstrip("m"),
        category=category,
        digits=5 if point < 0.001 else 2,
        point=point,
        trade_mode=trade_mode,
        visible=True,
        availability_status="AVAILABLE" if trade_mode != 0 else "DISABLED_OR_VIEW_ONLY",
    )


def _make_tick(
    broker_symbol: str,
    bid: float = 1.0850,
    ask: float = 1.0851,
    age_sec: float = 0.5,
    now_utc: datetime | None = None,
    validity: DataValidityStatus = DataValidityStatus.VALID,
) -> NormalizedTick:
    now = now_utc or datetime.now(UTC)
    broker_ts = now - timedelta(seconds=age_sec)
    return NormalizedTick(
        broker_symbol=broker_symbol,
        internal_symbol=broker_symbol.split(".")[0],
        bid=bid,
        ask=ask,
        spread=round(ask - bid, 8),
        mid_price=round((bid + ask) / 2.0, 8),
        broker_timestamp_utc=broker_ts,
        broker_time_msc=int(broker_ts.timestamp() * 1000),
        local_receipt_utc=now,
        freshness_seconds=age_sec,
        validity_status=validity,
    )


# --- [MOCKED] Registry Tests ---


def test_mocked_scanner_registry_classification_and_changes() -> None:
    fake = FakeMT5Service()
    fake.fake_symbols.append(
        {
            "name": "ETHUSDm",
            "path": "Crypto\\ETHUSDm",
            "currency_base": "ETH",
            "currency_profit": "USD",
            "digits": 2,
            "point": 0.01,
            "trade_mode": 4,
            "visible": True,
        }
    )
    discovery = SymbolDiscoveryService(fake, MarketDataNormalizer(), MarketDataValidator())
    reg = ScannerSymbolRegistry(discovery)
    syms = reg.sync()
    assert len(syms) == 4
    assert reg.get_sub_category("EURUSD.a") == InstrumentSubCategory.MAJOR
    assert reg.get_sub_category("BTCUSDm") == InstrumentSubCategory.BTC
    assert reg.get_sub_category("ETHUSDm") == InstrumentSubCategory.ETH

    # Simulate spec change and removed symbol
    fake.fake_symbols[0]["trade_mode"] = 0
    fake.fake_symbols.pop()  # remove ETHUSDm
    reg.sync()
    assert "ETHUSDm" in reg.unavailable_symbols
    assert len(reg.spec_changes) >= 1


# --- [MOCKED] Data Quality, Stale (>5s), 10x Spread Spike & Weekend Closure ---


def test_mocked_filters_stale_spike_and_weekend() -> None:
    flt = MarketConditionFilter(ScannerFilterConfig(stale_threshold_sec=5.0))
    sym = _make_symbol("EURUSD.a")
    # Wednesday 12:00 UTC (active Forex session)
    wed = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)

    # 1. Build 4 baseline ticks (~10 points spread)
    for _ in range(4):
        res = flt.evaluate(sym, _make_tick("EURUSD.a", 1.08500, 1.08510, 0.5, wed), now_utc=wed)
        assert res["scanner_status"] == ScannerStatus.ACTIVE
        assert res["is_tradable"] is True

    # 2. Sudden 10x spread spike (100 points > 80 max & 10x baseline 10)
    spike_res = flt.evaluate(sym, _make_tick("EURUSD.a", 1.08500, 1.08600, 0.5, wed), now_utc=wed)
    assert spike_res["scanner_status"] == ScannerStatus.WIDE_SPREAD
    assert spike_res["is_tradable"] is False

    # 3. Stale tick (> 5s)
    stale_res = flt.evaluate(sym, _make_tick("EURUSD.a", 1.08500, 1.08510, 8.0, wed), now_utc=wed)
    assert stale_res["scanner_status"] == ScannerStatus.STALE
    assert stale_res["is_tradable"] is False

    # 4. Invalid Bid/Ask
    bad_res = flt.evaluate(
        sym,
        _make_tick("EURUSD.a", 0.0, 1.08510, 0.5, wed, validity=DataValidityStatus.INVALID_PRICE),
        now_utc=wed,
    )
    assert bad_res["scanner_status"] == ScannerStatus.INVALID_DATA
    assert bad_res["is_tradable"] is False

    # 5. Weekend Forex closure (Saturday 12:00 UTC)
    sat = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    wknd_res = flt.evaluate(sym, _make_tick("EURUSD.a", 1.08500, 1.08510, 1.0, sat), now_utc=sat)
    assert wknd_res["scanner_status"] == ScannerStatus.MARKET_CLOSED
    assert wknd_res["is_tradable"] is False


# --- [MOCKED] Ranking & Property Tests ---


def test_mocked_ranking_untradeable_never_eligible() -> None:
    ranker = ScannerRankingEngine(RankingWeights(), ScannerFilterConfig())
    s_active = ScannerSnapshot(
        broker_symbol="EURUSD.a",
        internal_symbol="EURUSD",
        category=InstrumentCategory.FOREX,
        bid=1.0850,
        ask=1.0851,
        spread_points=10.0,
        freshness_seconds=0.5,
        broker_trade_allowed=True,
        scanner_status=ScannerStatus.ACTIVE,
        is_tradable=True,
    )
    s_untradeable = ScannerSnapshot(
        broker_symbol="GBPUSD.a",
        internal_symbol="GBPUSD",
        category=InstrumentCategory.FOREX,
        bid=1.2500,
        ask=1.2501,
        spread_points=5.0,
        freshness_seconds=0.1,
        broker_trade_allowed=True,
        scanner_status=ScannerStatus.UNTRADEABLE,
        is_tradable=False,
        pinned=True,
        rejection_reasons=["Manual/filter rejection"],
    )
    ranked = ranker.rank([s_untradeable, s_active])
    assert ranked[0].broker_symbol == "EURUSD.a"
    assert ranked[1].broker_symbol == "GBPUSD.a"
    assert ranked[1].is_tradable is False


@given(
    spread_pts=st.floats(min_value=1.0, max_value=500.0, allow_nan=False, allow_infinity=False),
    freshness=st.floats(min_value=0.0, max_value=60.0, allow_nan=False, allow_infinity=False),
)
def test_property_ranking_untradeable_invariant(spread_pts: float, freshness: float) -> None:
    ranker = ScannerRankingEngine()
    snap = ScannerSnapshot(
        broker_symbol="TESTUSD",
        internal_symbol="TESTUSD",
        category=InstrumentCategory.FOREX,
        spread_points=spread_pts,
        freshness_seconds=freshness,
        scanner_status=ScannerStatus.WIDE_SPREAD,
        is_tradable=False,
    )
    ranked = ranker.rank([snap])
    assert ranked[0].is_tradable is False


# --- [MOCKED] 100 & 200-Symbol Concurrent Scan Tests ---


@pytest.mark.asyncio
async def test_mocked_200_symbol_scan_under_1000ms(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "scan200.db")
    sqlite.initialize()
    redis = RedisStore("redis://127.0.0.1:6399/0", enabled=False)
    fake = FakeMT5Service()
    fake.fake_symbols = [
        {
            "name": f"PAIR{i:03d}.a",
            "path": "Forex\\Majors" if i < 150 else "Crypto\\Alts",
            "currency_base": "EUR" if i < 150 else "BTC",
            "currency_profit": "USD",
            "digits": 5 if i < 150 else 2,
            "point": 0.00001 if i < 150 else 0.01,
            "trade_mode": 4,
            "visible": True,
        }
        for i in range(200)
    ]
    md = MarketDataEngine(fake, redis, sqlite)
    scanner = MultiMarketScannerEngine(md, redis, sqlite)
    scanner.watchlists.initialize()

    wed = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    preloaded = {
        f"PAIR{i:03d}.a": _make_tick(f"PAIR{i:03d}.a", 1.0850, 1.0851, 0.3, wed) for i in range(200)
    }

    ranked = await scanner.run_scan_cycle(
        refresh_registry=True, preloaded_ticks=preloaded, now_utc=wed
    )
    assert len(ranked) == 200
    assert scanner.metrics.last_scan_duration_ms < 1000.0
    ov = scanner.get_overview()
    assert ov.total_scanned == 200
    assert ov.active_forex == 150
    assert ov.active_crypto == 50


# --- [MOCKED] Watchlist Persistence & Reliability ---


def test_watchlist_persistence_across_restart(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "wl.db")
    sqlite.initialize()
    wm1 = WatchlistManager(sqlite)
    wm1.initialize()
    assert len(wm1.list_all()) == 3

    created = wm1.create(
        WatchlistCreate(name="My Scalpers", symbols=["EURUSD.a"], pinned_symbols=["EURUSD.a"])
    )
    wm1.update(created.id, WatchlistUpdate(symbols=["EURUSD.a", "BTCUSDm"]))

    # Simulate restart with fresh WatchlistManager
    wm2 = WatchlistManager(sqlite)
    wm2.initialize()
    loaded = wm2.get(created.id)
    assert loaded is not None
    assert loaded.symbols == ["EURUSD.a", "BTCUSDm"]
    assert wm2.delete(created.id) is True
    assert wm2.delete("all-instruments") is False


# --- [MOCKED] Scanner API & WebSocket Tests ---


def test_mocked_scanner_api_and_websocket(tmp_path: Path) -> None:
    cfg = Settings(
        ENVIRONMENT="test",
        LOG_DIR=tmp_path / "logs",
        SQLITE_PATH=tmp_path / "sqlite" / "test.db",
        DUCKDB_PATH=tmp_path / "duckdb" / "test.duckdb",
        PARQUET_DIR=tmp_path / "parquet",
        REDIS_ENABLED=False,
        MT5_TERMINAL_PATH=str(tmp_path / "missing.exe"),
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        services = app.state.services
        fake = FakeMT5Service()
        now_msc = int(datetime.now(UTC).timestamp() * 1000)
        fake.fake_ticks["EURUSD.a"] = {"bid": 1.0850, "ask": 1.0851, "time_msc": now_msc}
        services.mt5 = fake
        services.market_data.mt5 = fake
        services.market_data.symbols.mt5 = fake
        services.market_data.ticks.mt5 = fake

        scan_resp = client.post("/api/v1/scanner/scan?analyze=false")
        assert scan_resp.status_code == 200
        assert scan_resp.json()["scanned"] == 3

        assert client.get("/api/v1/scanner/status").status_code == 200
        assert client.get("/api/v1/scanner/overview").status_code == 200
        assert client.get("/api/v1/scanner/ranked").status_code == 200
        assert client.get("/api/v1/scanner/forex").status_code == 200
        assert client.get("/api/v1/scanner/crypto").status_code == 200
        assert client.get("/api/v1/scanner/symbols/EURUSD.a").status_code == 200
        assert client.get("/api/v1/scanner/symbols/MISSING").status_code == 404
        assert client.get("/api/v1/scanner/filters").status_code == 200
        assert client.get("/api/v1/scanner/performance").status_code == 200
        assert client.get("/api/v1/scanner/data-quality").status_code == 200

        with client.websocket_connect("/ws/scanner") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "scanner_connected"

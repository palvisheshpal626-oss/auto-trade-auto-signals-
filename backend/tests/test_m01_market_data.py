"""Phase 2 M01 Market Data Engine Tests (Mocked Unit/Property + Real MT5 Integration).

Tests are explicitly labeled [MOCKED] or [REAL_MT5] per Phase 2 QA rules.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from app.config import Settings
from app.main import create_app
from app.market_data.dom_adapter import DOMAdapter
from app.market_data.models import (
    SUPPORTED_TIMEFRAMES,
    DataValidityStatus,
    DOMAvailability,
    InstrumentCategory,
)
from app.market_data.mt5_service import MT5Service
from app.market_data.normalizer import MarketDataNormalizer, normalize_internal_symbol
from app.market_data.ohlc_engine import OHLCEngine
from app.market_data.symbol_discovery import SymbolDiscoveryService
from app.market_data.validator import MarketDataValidator
from app.persistence.sqlite_store import SQLiteStore


class FakeMT5Service(MT5Service):
    """[MOCKED] Deterministic in-memory MT5Service stub for edge/failure testing."""

    def __init__(self) -> None:
        super().__init__(terminal_path="C:/fake/terminal64.exe")
        self._connected = True
        self.fake_symbols: list[dict[str, Any]] = [
            {
                "name": "EURUSD.a",
                "path": "Forex\\Majors\\EURUSD.a",
                "description": "Euro vs US Dollar",
                "currency_base": "EUR",
                "currency_profit": "USD",
                "currency_margin": "EUR",
                "digits": 5,
                "point": 0.00001,
                "trade_tick_size": 0.00001,
                "trade_tick_value": 1.0,
                "trade_contract_size": 100000.0,
                "volume_min": 0.01,
                "volume_max": 100.0,
                "volume_step": 0.01,
                "trade_mode": 4,
                "spread": 12,
                "visible": True,
                "select": True,
                "bid": 1.08500,
                "ask": 1.08512,
            },
            {
                "name": "BTCUSDm",
                "path": "Crypto\\BTCUSDm",
                "description": "Bitcoin vs US Dollar",
                "currency_base": "BTC",
                "currency_profit": "USD",
                "currency_margin": "USD",
                "digits": 2,
                "point": 0.01,
                "trade_tick_size": 0.01,
                "trade_tick_value": 0.01,
                "trade_contract_size": 1.0,
                "volume_min": 0.01,
                "volume_max": 50.0,
                "volume_step": 0.01,
                "trade_mode": 4,
                "spread": 2500,
                "visible": False,  # Hidden symbol
                "select": False,
                "bid": 95000.0,
                "ask": 95025.0,
            },
            {
                "name": "XAUUSD",
                "path": "Metals\\XAUUSD",
                "description": "Gold vs US Dollar",
                "currency_base": "XAU",
                "currency_profit": "USD",
                "digits": 2,
                "point": 0.01,
                "trade_mode": 4,
                "visible": True,
            },
        ]
        self.fake_ticks: dict[str, dict[str, Any]] = {}
        self.fake_rates: dict[str, list[dict[str, Any]]] = {}
        self.fake_dom: dict[str, list[dict[str, Any]]] = {}
        self.dom_supported: set[str] = {"EURUSD.a"}
        self.released_dom: list[str] = []

    def initialize(self) -> bool:
        self._connected = True
        return True

    def ensure_connected(self) -> bool:
        return self._connected

    def get_terminal_info(self) -> dict[str, Any] | None:
        return {"name": "FakeMT5", "company": "TestBroker", "build": 4000, "connected": True}

    def get_account_info(self) -> dict[str, Any] | None:
        return {"login": 123456, "server": "Demo-Server", "currency": "USD", "trade_mode": "DEMO"}

    def get_timeframe_constant(self, mt5_constant_name: str) -> int | None:
        return hash(mt5_constant_name) % 10000

    def symbols_get(self, group: str | None = None) -> list[Any]:
        return self.fake_symbols

    def symbol_info(self, symbol: str) -> Any | None:
        for s in self.fake_symbols:
            if s["name"] == symbol:
                return s
        return None

    def symbol_info_tick(self, symbol: str) -> Any | None:
        return self.fake_ticks.get(symbol)

    def copy_ticks_from(self, symbol: str, date_from: datetime, count: int) -> Any:
        t = self.fake_ticks.get(symbol)
        return [t] if isinstance(t, dict) else t

    def copy_rates_from_pos(
        self, symbol: str, timeframe_const: int, start_pos: int, count: int
    ) -> Any:
        return self.fake_rates.get(symbol, [])

    def copy_rates_range(
        self, symbol: str, timeframe_const: int, date_from: datetime, date_to: datetime
    ) -> Any:
        return self.fake_rates.get(symbol, [])

    def market_book_add(self, symbol: str) -> bool:
        return symbol in self.dom_supported

    def market_book_get(self, symbol: str) -> list[Any]:
        return self.fake_dom.get(symbol, [])

    def market_book_release(self, symbol: str) -> bool:
        self.released_dom.append(symbol)
        return True


# --- [MOCKED] Symbol Discovery Tests ---


def test_mocked_symbol_discovery_suffixes_and_hidden() -> None:
    fake = FakeMT5Service()
    svc = SymbolDiscoveryService(fake, MarketDataNormalizer(), MarketDataValidator())

    all_syms = svc.discover_all(include_hidden=True)
    assert len(all_syms) == 3

    eur = next(s for s in all_syms if s.broker_symbol == "EURUSD.a")
    btc = next(s for s in all_syms if s.broker_symbol == "BTCUSDm")
    xau = next(s for s in all_syms if s.broker_symbol == "XAUUSD")

    assert eur.internal_symbol == "EURUSD"
    assert eur.category == InstrumentCategory.FOREX
    assert btc.internal_symbol == "BTCUSD"
    assert btc.category == InstrumentCategory.CRYPTO
    assert btc.visible is False
    assert xau.category == InstrumentCategory.METALS

    visible_only = svc.discover_all(include_hidden=False)
    assert len(visible_only) == 2

    fake.fake_symbols = []
    assert svc.discover_all() == []


# --- [MOCKED] Tick Processing & Validation Tests ---


def test_mocked_tick_validation_edge_cases() -> None:
    norm = MarketDataNormalizer()
    val = MarketDataValidator(stale_tick_threshold_sec=5.0)
    now = datetime.now(UTC)
    now_msc = int(now.timestamp() * 1000)

    t_valid = norm.normalize_tick(
        "EURUSD.a",
        {"bid": 1.0850, "ask": 1.0852, "last": 0.0, "volume": 10, "time_msc": now_msc},
        local_receipt_utc=now,
    )
    t_dup = norm.normalize_tick(
        "EURUSD.a",
        {"bid": 1.0850, "ask": 1.0852, "last": 0.0, "volume": 10, "time_msc": now_msc},
        local_receipt_utc=now,
    )
    t_ooo = norm.normalize_tick(
        "EURUSD.a",
        {"bid": 1.0851, "ask": 1.0853, "time_msc": now_msc - 1000},
        local_receipt_utc=now,
    )
    t_bad_price = norm.normalize_tick(
        "EURUSD.a",
        {"bid": 0.0, "ask": 1.0852, "time_msc": now_msc + 100},
        local_receipt_utc=now,
    )
    t_inverted = norm.normalize_tick(
        "EURUSD.a",
        {"bid": 1.0860, "ask": 1.0850, "time_msc": now_msc + 200},
        local_receipt_utc=now,
    )
    t_stale = norm.normalize_tick(
        "EURUSD.a",
        {"bid": 1.0850, "ask": 1.0852, "time_msc": now_msc - 60000},
        local_receipt_utc=now,
    )

    valid, rejected = val.validate_ticks_batch(
        [t_valid, t_dup, t_ooo, t_bad_price, t_inverted, t_stale], now_utc=now
    )
    assert len(valid) == 1
    assert len(rejected) == 5
    statuses = [r.validity_status for r in rejected]
    assert DataValidityStatus.DUPLICATE in statuses
    assert DataValidityStatus.OUT_OF_ORDER in statuses
    assert DataValidityStatus.INVALID_PRICE in statuses
    assert DataValidityStatus.INVALID_SPREAD in statuses
    assert DataValidityStatus.STALE in statuses


@given(
    bid=st.floats(min_value=0.1, max_value=100000.0, allow_nan=False, allow_infinity=False),
    spread=st.floats(min_value=0.00001, max_value=1.0, allow_nan=False, allow_infinity=False),
)
def test_property_normalized_tick_spread_and_mid(bid: float, spread: float) -> None:
    norm = MarketDataNormalizer()
    ask = bid + spread
    now = datetime.now(UTC)
    t = norm.normalize_tick(
        "EURUSD",
        {"bid": bid, "ask": ask, "time_msc": int(now.timestamp() * 1000)},
        local_receipt_utc=now,
    )
    assert t.spread is not None and t.spread >= 0
    assert t.mid_price is not None and bid <= t.mid_price <= ask
    assert normalize_internal_symbol("EURUSD.a") == "EURUSD"


# --- [MOCKED] OHLC Processing & All 21 Timeframes Tests ---


def test_mocked_ohlc_all_timeframes_and_validation() -> None:
    assert len(SUPPORTED_TIMEFRAMES) == 21
    fake = FakeMT5Service()
    t0 = int(datetime(2026, 12, 1, 10, 0, tzinfo=UTC).timestamp())
    fake.fake_rates["EURUSD.a"] = [
        {
            "time": t0,
            "open": 1.08,
            "high": 1.09,
            "low": 1.07,
            "close": 1.085,
            "tick_volume": 100,
            "spread": 10,
            "real_volume": 0,
        },
        {
            "time": t0,
            "open": 1.08,
            "high": 1.09,
            "low": 1.07,
            "close": 1.085,
            "tick_volume": 100,
            "spread": 10,
            "real_volume": 0,
        },  # duplicate
        {
            "time": t0 + 900,
            "open": 1.085,
            "high": 1.07,
            "low": 1.08,
            "close": 1.082,
            "tick_volume": 50,
            "spread": 10,
            "real_volume": 0,
        },  # invalid high < low
        {
            "time": t0 + 3600,
            "open": 1.085,
            "high": 1.095,
            "low": 1.081,
            "close": 1.090,
            "tick_volume": 120,
            "spread": 10,
            "real_volume": 0,
        },  # gap after t0
    ]

    engine = OHLCEngine(fake, MarketDataNormalizer(), MarketDataValidator())
    res = engine.get_candles_by_count("EURUSD.a", "M15", count=10)
    assert len(res["valid_candles"]) == 2
    assert res["valid_candles"][0].real_volume is None  # 0 not fabricated as real volume
    assert len(res["rejected_candles"]) == 2
    assert len(res["gaps"]) == 1

    # Empty history
    empty_res = engine.get_candles_by_count("MISSING", "H1", count=10)
    assert empty_res["valid_candles"] == []


# --- [MOCKED] DOM Adapter Tests ---


def test_mocked_dom_supported_unsupported_and_release() -> None:
    fake = FakeMT5Service()
    fake.fake_dom["EURUSD.a"] = [
        {"type": 2, "price": 1.0850, "volume": 5.0},
        {"type": 1, "price": 1.0852, "volume": 3.0},
    ]
    dom = DOMAdapter(fake)

    ok_snap = dom.get_snapshot("EURUSD.a")
    assert ok_snap.availability == DOMAvailability.BROKER_DOM
    assert len(ok_snap.bids) == 1 and len(ok_snap.asks) == 1

    unavail = dom.get_snapshot("BTCUSDm")
    assert unavail.availability == DOMAvailability.UNAVAILABLE
    assert "unavailable" in (unavail.limitation_note or "").lower()

    dom.release_all()
    assert "EURUSD.a" in fake.released_dom


# --- [MOCKED] SQLite Checkpoints, Rejected Records & Outbox Recovery ---


def test_sqlite_m01_checkpoints_rejected_and_outbox(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "m01.db")
    store.initialize()

    store.upsert_checkpoint("EURUSD.a", "M15", "2026-12-15T10:00:00+00:00", 200)
    cp = store.get_checkpoint("EURUSD.a", "M15")
    assert cp is not None and cp["records_count"] == 200

    store.record_rejected("TICK", "EURUSD.a", "STALE", ["age > 10s"], {"bid": 1.08})
    rejected = store.list_rejected()
    assert len(rejected) == 1 and rejected[0]["validity_status"] == "STALE"

    assert store.enqueue_outbox("BAR_CLOSE", "EURUSD.a:M15:100", {"close": 1.085}) is True
    assert store.enqueue_outbox("BAR_CLOSE", "EURUSD.a:M15:100", {"close": 1.085}) is False  # dedup
    pending = store.pending_outbox()
    assert len(pending) == 1
    store.mark_outbox_synced(pending[0]["id"])
    assert store.pending_outbox() == []


# --- [MOCKED] API & WebSocket Tests ---


def test_mocked_market_api_and_websocket(tmp_path: Path) -> None:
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
        # Replace mt5 service with FakeMT5Service for endpoint contract testing
        fake = FakeMT5Service()
        now_msc = int(datetime.now(UTC).timestamp() * 1000)
        fake.fake_ticks["EURUSD.a"] = {"bid": 1.0850, "ask": 1.0852, "time_msc": now_msc}
        fake.fake_rates["EURUSD.a"] = [
            {
                "time": int((datetime.now(UTC) - timedelta(minutes=15)).timestamp()),
                "open": 1.08,
                "high": 1.09,
                "low": 1.07,
                "close": 1.085,
                "tick_volume": 10,
                "spread": 10,
                "real_volume": 0,
            }
        ]
        services = app.state.services
        services.mt5 = fake
        services.market_data.mt5 = fake
        services.market_data.symbols.mt5 = fake
        services.market_data.ticks.mt5 = fake
        services.market_data.ohlc.mt5 = fake
        services.market_data.dom.mt5 = fake

        assert client.get("/api/v1/market/timeframes").json()["count"] == 21
        syms = client.get("/api/v1/market/symbols?refresh=true").json()
        assert syms["total"] == 3

        assert client.get("/api/v1/market/tick/EURUSD.a").status_code == 200
        assert client.get("/api/v1/market/tick/NOPE").status_code == 404
        assert client.get("/api/v1/market/candles/EURUSD.a?timeframe=BAD").status_code == 422
        assert (
            client.get("/api/v1/market/candles/EURUSD.a?timeframe=M15").json()["valid_count"] == 1
        )
        assert (
            client.get("/api/v1/market/dom/BTCUSDm").json()["dom"]["availability"] == "UNAVAILABLE"
        )
        assert client.get("/api/v1/market/data-health").status_code == 200

        with client.websocket_connect("/ws/market-data?symbols=EURUSD.a") as ws:
            sub_msg = ws.receive_json()
            assert sub_msg["type"] == "subscribed"


# --- [REAL_MT5] Integration Check Against Local Windows Terminal ---


def test_real_mt5_terminal_integration() -> None:
    """[REAL_MT5] Probes the actual local MT5 installation without mocking."""
    cfg = Settings()
    svc = MT5Service(
        terminal_path=cfg.MT5_TERMINAL_PATH,
        login=cfg.MT5_LOGIN,
        password=cfg.MT5_PASSWORD.get_secret_value(),
        server=cfg.MT5_SERVER,
    )
    try:
        health = svc.health_check()
        assert health["package_installed"] is True
        assert health["terminal_installed"] is True
        assert health["status"] in {"connected", "terminal_open_no_session", "disconnected"}
    finally:
        svc.shutdown()

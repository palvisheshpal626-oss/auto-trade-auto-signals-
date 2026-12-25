"""Phase 6 M07 Buyer/Seller & M08 Order Flow Tests (Data Integrity, Mocked & API)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from app.config import Settings
from app.intelligence.chart_ta.indicators import IndicatorEngine
from app.intelligence.order_flow.aggressor_delta import (
    CVDEngine,
    TickAggressorClassifier,
    VolumeDeltaEngine,
)
from app.intelligence.order_flow.dom_analyzer import DOMOrderFlowAnalyzer
from app.intelligence.order_flow.models import (
    AggressorSide,
    DataProvenance,
)
from app.intelligence.order_flow.profile_footprint import (
    AbsorptionDetector,
    DeltaDivergenceDetector,
    FootprintEngine,
    VolumeProfileEngine,
)
from app.main import create_app
from app.market_data.dom_adapter import DOMAdapter
from app.market_data.models import (
    DOMAvailability,
    DOMLevel,
    NormalizedCandle,
    NormalizedDOM,
    NormalizedTick,
)
from tests.test_m01_market_data import FakeMT5Service


def _gen_ticks(n: int = 20) -> list[NormalizedTick]:
    now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    ticks: list[NormalizedTick] = []
    for i in range(n):
        bid = round(1.0850 + (i % 5) * 0.0001, 5)
        ask = round(bid + 0.0002, 5)
        # Alternate ask-side (BUY), bid-side (SELL), and unchanged (UNKNOWN)
        if i % 3 == 0:
            last = ask
        elif i % 3 == 1:
            last = bid
        else:
            last = None
        ticks.append(
            NormalizedTick(
                broker_symbol="EURUSD.a",
                internal_symbol="EURUSD",
                bid=bid,
                ask=ask,
                last=last,
                volume=10.0,
                broker_timestamp_utc=now + timedelta(seconds=i),
                broker_time_msc=int((now + timedelta(seconds=i)).timestamp() * 1000),
                local_receipt_utc=now + timedelta(seconds=i),
                mid_price=round((bid + ask) / 2.0, 5),
            )
        )
    return ticks


def _gen_candles(n: int = 40) -> list[NormalizedCandle]:
    t0 = datetime(2026, 12, 15, 0, 0, tzinfo=UTC)
    bars: list[NormalizedCandle] = []
    for i in range(n):
        o = round(1.0800 + i * 0.0002, 5)
        c = round(o + (0.0004 if i % 2 == 0 else -0.0001), 5)
        h = round(max(o, c) + 0.0003, 5)
        low_p = round(min(o, c) - 0.0002, 5)
        bars.append(
            NormalizedCandle(
                broker_symbol="EURUSD.a",
                internal_symbol="EURUSD",
                timeframe="M15",
                timestamp_utc=t0 + timedelta(minutes=15 * i),
                open=o,
                high=h,
                low=low_p,
                close=c,
                tick_volume=100 + i * 5,
            )
        )
    return bars


# --- Tick Aggressor Classifier & Data Integrity ---


def test_tick_aggressor_classifier_and_unknown_preservation() -> None:
    ticks = _gen_ticks(12)
    classified = TickAggressorClassifier().classify_batch(ticks)
    assert len(classified) == 12
    sides = {t.classification for t in classified}
    assert AggressorSide.BUY in sides
    assert AggressorSide.SELL in sides
    assert all(t.data_provenance == DataProvenance.ESTIMATED_TICK_FLOW for t in classified)

    # Unchanged price tick with no last -> UNKNOWN
    now = datetime(2026, 12, 15, 12, 5, tzinfo=UTC)
    unchanged = [
        NormalizedTick(
            broker_symbol="EURUSD.a",
            internal_symbol="EURUSD",
            bid=1.0850,
            ask=1.0852,
            mid_price=1.0851,
            broker_timestamp_utc=now,
            broker_time_msc=int(now.timestamp() * 1000),
            local_receipt_utc=now,
        ),
        NormalizedTick(
            broker_symbol="EURUSD.a",
            internal_symbol="EURUSD",
            bid=1.0850,
            ask=1.0852,
            mid_price=1.0851,
            broker_timestamp_utc=now + timedelta(seconds=1),
            broker_time_msc=int((now + timedelta(seconds=1)).timestamp() * 1000),
            local_receipt_utc=now + timedelta(seconds=1),
        ),
    ]
    res = TickAggressorClassifier().classify_batch(unchanged)
    assert all(r.classification == AggressorSide.UNKNOWN for r in res)


@given(
    buy_v=st.floats(min_value=0.0, max_value=10000.0, allow_nan=False, allow_infinity=False),
    sell_v=st.floats(min_value=0.0, max_value=10000.0, allow_nan=False, allow_infinity=False),
)
def test_property_delta_equals_buy_minus_sell(buy_v: float, sell_v: float) -> None:
    now = datetime.now(UTC)
    from app.intelligence.order_flow.models import ClassifiedTick

    ticks = [
        ClassifiedTick(
            tick_id="1",
            symbol="EURUSD",
            event_timestamp_utc=now,
            calculation_timestamp_utc=now,
            trade_volume=max(buy_v, 1.0),
            classification=AggressorSide.BUY,
            classification_method="TEST",
        ),
        ClassifiedTick(
            tick_id="2",
            symbol="EURUSD",
            event_timestamp_utc=now,
            calculation_timestamp_utc=now,
            trade_volume=max(sell_v, 1.0),
            classification=AggressorSide.SELL,
            classification_method="TEST",
        ),
    ]
    _flow, delta = VolumeDeltaEngine().from_classified_ticks("EURUSD", ticks)
    assert abs(delta.net_delta - (delta.buy_volume - delta.sell_volume)) < 1e-3


# --- CVD, Volume Profile (POC/VAH/VAL), Footprint, Absorption & Divergence ---


def test_cvd_volume_profile_footprint_and_absorption() -> None:
    bars = _gen_candles(40)
    cvd_roll = CVDEngine().compute("EURUSD.a", bars, mode="ROLLING")
    cvd_daily = CVDEngine().compute("EURUSD.a", bars, mode="DAILY")
    assert len(cvd_roll.series) == 40
    assert cvd_daily.mode == "DAILY"

    vp = VolumeProfileEngine().build("EURUSD.a", bars)
    assert vp.poc is not None and vp.vah is not None and vp.val is not None
    assert vp.val <= vp.poc <= vp.vah
    assert vp.data_provenance == DataProvenance.ESTIMATED_TICK_FLOW

    ticks = TickAggressorClassifier().classify_batch(_gen_ticks(18))
    fp = FootprintEngine().build_bar("EURUSD.a", bars[-1], classified_ticks=ticks, min_volume=1.0)
    assert fp.total_volume > 0
    assert fp.data_provenance == DataProvenance.ESTIMATED_TICK_FLOW

    abs_events = AbsorptionDetector(IndicatorEngine()).detect("EURUSD.a", bars)
    assert isinstance(abs_events, list)

    divs = DeltaDivergenceDetector().detect("EURUSD.a", bars)
    assert isinstance(divs, list)


# --- DOM Imbalance, Walls, Sweeps, Spoofing & Unavailable Handling ---


def test_dom_analyzer_available_and_unavailable() -> None:
    fake = FakeMT5Service()
    analyzer = DOMOrderFlowAnalyzer(DOMAdapter(fake))
    now = datetime.now(UTC)

    # 1. Unavailable DOM
    unavail = analyzer.analyze(
        "BTCUSDm",
        snapshot=NormalizedDOM(
            broker_symbol="BTCUSDm",
            internal_symbol="BTCUSD",
            availability=DOMAvailability.UNAVAILABLE,
            local_receipt_utc=now,
            limitation_note="Unsupported by broker.",
        ),
    )
    assert unavail["imbalance"].available is False  # type: ignore[attr-defined]
    assert unavail["imbalance"].data_provenance == DataProvenance.UNAVAILABLE  # type: ignore[attr-defined]

    # 2. Available Broker DOM with large bid wall disappearing rapidly -> sweep + spoof heuristic
    s1 = NormalizedDOM(
        broker_symbol="EURUSD.a",
        internal_symbol="EURUSD",
        availability=DOMAvailability.BROKER_DOM,
        bids=[DOMLevel(price=1.0850, volume=100.0), DOMLevel(price=1.0849, volume=10.0)],
        asks=[DOMLevel(price=1.0852, volume=12.0), DOMLevel(price=1.0853, volume=10.0)],
        local_receipt_utc=now,
    )
    r1 = analyzer.analyze("EURUSD.a", snapshot=s1, wall_multiplier=3.0)
    assert r1["imbalance"].available is True  # type: ignore[attr-defined]
    assert r1["imbalance"].data_provenance == DataProvenance.BROKER_DOM  # type: ignore[attr-defined]
    assert len(r1["liquidity_walls"]) == 1  # type: ignore[arg-type]

    s2 = NormalizedDOM(
        broker_symbol="EURUSD.a",
        internal_symbol="EURUSD",
        availability=DOMAvailability.BROKER_DOM,
        bids=[DOMLevel(price=1.0850, volume=5.0), DOMLevel(price=1.0849, volume=10.0)],
        asks=[DOMLevel(price=1.0852, volume=12.0), DOMLevel(price=1.0853, volume=10.0)],
        local_receipt_utc=now + timedelta(seconds=1),
    )
    r2 = analyzer.analyze("EURUSD.a", snapshot=s2, wall_multiplier=3.0)
    assert len(r2["dom_sweeps"]) == 1  # type: ignore[arg-type]
    assert len(r2["spoofing_heuristics"]) == 1  # type: ignore[arg-type]


# --- Full Order Flow API Integration ---


@pytest.mark.asyncio
async def test_order_flow_api_endpoints(tmp_path: Path) -> None:
    cfg = Settings(
        ENVIRONMENT="test",
        LOG_DIR=tmp_path / "logs",
        SQLITE_PATH=tmp_path / "sqlite" / "test.db",
        DUCKDB_PATH=tmp_path / "duckdb" / "test.duckdb",
        PARQUET_DIR=tmp_path / "parquet",
        REDIS_ENABLED=False,
        MT5_TERMINAL_PATH=str(tmp_path / "missing.exe"),
    )
    bars = _gen_candles(40)
    ticks = _gen_ticks(15)
    app = create_app(cfg)
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/order-flow/analyze/EURUSD.a",
            json={
                "timeframe": "M15",
                "candles": [b.model_dump(mode="json") for b in bars],
                "ticks": [t.model_dump(mode="json") for t in ticks],
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["summary"]["data_provenance"] == "ESTIMATED_TICK_FLOW"
        assert body["summary"]["volume_profile"]["poc"] is not None

        assert client.get("/api/v1/order-flow/overview/EURUSD.a").status_code == 200
        assert client.get("/api/v1/order-flow/delta/EURUSD.a").status_code == 200
        assert client.get("/api/v1/order-flow/cvd/EURUSD.a").status_code == 200
        assert client.get("/api/v1/order-flow/poc/EURUSD.a").status_code == 200
        assert client.get("/api/v1/order-flow/dom/EURUSD.a").status_code == 200
        assert client.get("/api/v1/order-flow/data-quality/EURUSD.a").status_code == 200
        assert client.get("/api/v1/order-flow/multi-timeframe/EURUSD.a").status_code == 200

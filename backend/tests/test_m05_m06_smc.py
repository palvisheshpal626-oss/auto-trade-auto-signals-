"""Phase 5 M05 Price Action & M06 SMC Engine Tests (Anti-Repainting, Lookahead & Replay)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from app.config import Settings
from app.intelligence.chart_ta.models import TrendDirection
from app.intelligence.smc_pa.liquidity_sessions import (
    LiquidityEngine,
    PremiumDiscountEngine,
    SessionRangeEngine,
)
from app.intelligence.smc_pa.models import (
    ConfirmationState,
    MitigationState,
    SMCZoneType,
    StructureTier,
)
from app.intelligence.smc_pa.swings_structure import (
    FractalSwingDetector,
    StructureStateMachine,
)
from app.intelligence.smc_pa.zones import FVGEngine, OrderBlockEngine
from app.main import create_app
from app.market_data.models import NormalizedCandle


def _bar(
    idx: int, o: float, h: float, low_p: float, c: float, t0: datetime | None = None
) -> NormalizedCandle:
    base = t0 or datetime(2026, 12, 15, 0, 0, tzinfo=UTC)
    return NormalizedCandle(
        broker_symbol="EURUSD.a",
        internal_symbol="EURUSD",
        timeframe="M15",
        timestamp_utc=base + timedelta(minutes=15 * idx),
        open=o,
        high=h,
        low=low_p,
        close=c,
        tick_volume=100,
    )


def _gen_swing_wave(count: int = 80) -> list[NormalizedCandle]:
    """Generate a deterministic multi-swing wave for structure & zone tests."""
    import math

    bars: list[NormalizedCandle] = []
    prev = 1.0800
    for i in range(count):
        mid = 1.0800 + 0.0040 * math.sin(i * 0.41) + i * 0.00015
        o = round(prev, 5)
        c = round(mid, 5)
        h = round(max(o, c) + 0.0007 + (i % 2) * 0.00002, 5)
        low_p = round(min(o, c) - 0.0007 - (i % 2) * 0.00002, 5)
        bars.append(_bar(i, o, h, low_p, c))
        prev = c
    return bars


# --- Swing Detection & Zero-Lookahead / Anti-Repainting ---


def test_swing_detector_confirmed_vs_developing_and_insufficient() -> None:
    det = FractalSwingDetector()
    assert det.detect([], left=5, right=5) == []

    bars = _gen_swing_wave(40)
    ext = det.detect(bars, tier=StructureTier.EXTERNAL, left=5, right=5)
    internal = det.detect(bars, tier=StructureTier.INTERNAL, left=2, right=2)
    assert len(internal) >= len(ext) > 0

    for sw in ext:
        if sw.confirmation_state == ConfirmationState.CONFIRMED:
            assert sw.confirmation_index == sw.candle_index + 5
            assert sw.confirmation_index < len(bars)
        else:
            assert sw.confirmation_index == len(bars) - 1


@given(cutoff=st.integers(min_value=25, max_value=70))
def test_property_historical_replay_zero_lookahead(cutoff: int) -> None:
    """Appending future bars must NEVER alter confirmed swings or structure events <= cutoff."""
    bars = _gen_swing_wave(80)
    det = FractalSwingDetector()
    sm = StructureStateMachine()

    sw_prefix = [
        s
        for s in det.detect(bars[:cutoff], tier=StructureTier.INTERNAL, left=2, right=2)
        if s.confirmation_state == ConfirmationState.CONFIRMED
    ]
    sw_full = [
        s
        for s in det.detect(bars, tier=StructureTier.INTERNAL, left=2, right=2)
        if s.confirmation_state == ConfirmationState.CONFIRMED and s.confirmation_index < cutoff
    ]
    assert [(s.candle_index, s.swing_type, s.price) for s in sw_prefix] == [
        (s.candle_index, s.swing_type, s.price) for s in sw_full
    ]

    ev_prefix = sm.analyze(bars[:cutoff], sw_prefix, tier=StructureTier.INTERNAL)["events"]
    ev_full = [
        e
        for e in sm.analyze(bars, sw_full, tier=StructureTier.INTERNAL)["events"]  # type: ignore[arg-type]
        if e.source_candle_index < cutoff
    ]
    assert [(e.event_type, e.direction, e.source_candle_index) for e in ev_prefix] == [  # type: ignore[attr-defined]
        (e.event_type, e.direction, e.source_candle_index) for e in ev_full
    ]


# --- BOS, CHoCH, MSS, Order Blocks & Mitigation ---


def test_structure_bos_choch_mss_and_order_blocks() -> None:
    bars = _gen_swing_wave(80)
    det = FractalSwingDetector()
    sm = StructureStateMachine()
    swings = det.detect(bars, tier=StructureTier.INTERNAL, left=2, right=2)
    res = sm.analyze(bars, swings, tier=StructureTier.INTERNAL, displacement_indices={20, 35, 50})
    assert res["trend"] in {TrendDirection.BULLISH, TrendDirection.BEARISH, TrendDirection.NEUTRAL}
    assert len(res["events"]) > 0  # type: ignore[arg-type]

    ob_eng = OrderBlockEngine()
    obs, brks, mits = ob_eng.detect_order_blocks(bars, res["events"], tier=StructureTier.INTERNAL)  # type: ignore[arg-type]
    assert len(obs) > 0
    assert all(z.zone_type == SMCZoneType.ORDER_BLOCK for z in obs)
    assert all(z.mitigation_state in set(MitigationState) for z in obs)
    assert isinstance(brks, list) and isinstance(mits, list)


# --- FVG & IFVG ---


def test_fvg_and_ifvg_detection() -> None:
    # Craft explicit Bullish FVG: bar 0 high=1.0810, bar 2 low=1.0820, then violate & retest
    bars = [
        _bar(0, 1.0800, 1.0810, 1.0795, 1.0808),
        _bar(1, 1.0808, 1.0825, 1.0807, 1.0822),
        _bar(2, 1.0822, 1.0835, 1.0820, 1.0830),  # Bullish FVG [1.0810, 1.0820]
        _bar(3, 1.0830, 1.0832, 1.0800, 1.0802),  # Violates below 1.0810
        _bar(4, 1.0802, 1.0815, 1.0800, 1.0805),  # Retests [1.0810, 1.0820] -> IFVG
    ]
    fvgs, ifvgs = FVGEngine().detect(bars, min_gap_pct=0.0001)
    assert len(fvgs) >= 1
    bull_fvg = next(f for f in fvgs if f.zone_id == "FVG-BULL-2")
    assert bull_fvg.direction == TrendDirection.BULLISH
    assert bull_fvg.mitigation_state == MitigationState.INVALIDATED
    assert len(ifvgs) == 1
    assert ifvgs[0].zone_type == SMCZoneType.IFVG
    assert ifvgs[0].direction == TrendDirection.BEARISH


# --- Liquidity, Sweeps, Premium/Discount & Sessions ---


def test_liquidity_sweeps_premium_discount_and_sessions() -> None:
    bars = _gen_swing_wave(60)
    swings = FractalSwingDetector().detect(bars, tier=StructureTier.EXTERNAL, left=3, right=3)
    liq = LiquidityEngine()
    pools = liq.map_pools(bars, swings)
    assert len(pools) > 0

    updated_pools, sweeps = liq.detect_sweeps(bars, pools, displacement_indices={30, 45})
    assert len(updated_pools) == len(pools)
    assert isinstance(sweeps, list)

    pd_range = PremiumDiscountEngine().calculate(bars, swings)
    assert pd_range is not None
    assert pd_range.current_zone in {"PREMIUM", "DISCOUNT", "EQUILIBRIUM"}
    assert "50.0%" in pd_range.subdivisions

    sess = SessionRangeEngine().compute_sessions(bars)
    assert len(sess) >= 1


# --- Full SMC API Integration ---


def test_smc_api_endpoints(tmp_path: Path) -> None:
    cfg = Settings(
        ENVIRONMENT="test",
        LOG_DIR=tmp_path / "logs",
        SQLITE_PATH=tmp_path / "sqlite" / "test.db",
        DUCKDB_PATH=tmp_path / "duckdb" / "test.duckdb",
        PARQUET_DIR=tmp_path / "parquet",
        REDIS_ENABLED=False,
        MT5_TERMINAL_PATH=str(tmp_path / "missing.exe"),
    )
    bars = _gen_swing_wave(80)
    app = create_app(cfg)
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/smc/analyze/EURUSD.a",
            json={"timeframe": "M15", "candles": [b.model_dump(mode="json") for b in bars]},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["symbol"] == "EURUSD.a"
        assert len(data["external_swings"]) > 0
        assert data["premium_discount"] is not None

        assert client.get("/api/v1/price-action/structure/EURUSD.a").status_code == 200
        assert client.get("/api/v1/price-action/swings/EURUSD.a").status_code == 200
        assert client.get("/api/v1/smc/overview/EURUSD.a").status_code == 200
        assert client.get("/api/v1/smc/order-blocks/EURUSD.a").status_code == 200
        assert client.get("/api/v1/smc/fvg/EURUSD.a").status_code == 200
        assert client.get("/api/v1/smc/liquidity/EURUSD.a").status_code == 200
        assert client.get("/api/v1/smc/zones/EURUSD.a").status_code == 200
        assert client.get("/api/v1/smc/multi-timeframe/EURUSD.a").status_code == 200

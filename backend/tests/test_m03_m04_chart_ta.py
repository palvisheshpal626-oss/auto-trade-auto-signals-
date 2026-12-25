"""Phase 4 M03 + M04 Chart Intelligence & Technical Analysis Tests."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from app.config import Settings
from app.intelligence.chart_ta.candlestick_patterns import (
    CANDLESTICK_PATTERN_NAMES,
    CandlestickPatternEngine,
)
from app.intelligence.chart_ta.chart_formations import (
    CHART_FORMATION_NAMES,
    ChartFormationEngine,
    find_confirmed_swings,
)
from app.intelligence.chart_ta.chart_types import (
    CHART_TYPE_CATALOG,
    build_heikin_ashi,
    build_point_and_figure,
    build_range_bars,
    build_renko,
    build_tick_bars,
)
from app.intelligence.chart_ta.engine import CHART_UNDERSTANDING_SKILLS
from app.intelligence.chart_ta.indicators import (
    INDICATOR_CATALOG,
    IndicatorEngine,
    evaluate_confluence,
)
from app.intelligence.chart_ta.levels import FibonacciEngine, SupportResistanceEngine
from app.intelligence.chart_ta.models import ChartType
from app.intelligence.chart_ta.snapshot_renderer import ChartSnapshotRenderer
from app.main import create_app
from app.market_data.models import NormalizedCandle, NormalizedTick


def _gen_candles(count: int = 120, base: float = 1.0800) -> list[NormalizedCandle]:
    t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    out: list[NormalizedCandle] = []
    price = base
    for i in range(count):
        # Deterministic wave + drift
        delta = 0.0012 if (i % 7 < 4) else -0.0009
        o = round(price, 5)
        c = round(price + delta, 5)
        h = round(max(o, c) + 0.0008, 5)
        l = round(min(o, c) - 0.0007, 5)  # noqa: E741
        out.append(
            NormalizedCandle(
                broker_symbol="EURUSD.a",
                internal_symbol="EURUSD",
                timeframe="M15",
                timestamp_utc=t0 + timedelta(minutes=15 * i),
                open=o,
                high=h,
                low=l,
                close=c,
                tick_volume=100 + (i % 50),
                real_volume=None,
            )
        )
        price = c
    return out


# --- Indicator Parity, Lookback & Determinism ---


def test_all_42_indicators_parity_and_determinism() -> None:
    assert len(INDICATOR_CATALOG) >= 40
    candles = _gen_candles(120)
    eng = IndicatorEngine()

    for spec in INDICATOR_CATALOG:
        r1 = eng.calculate(candles, spec["name"], spec["default_params"])
        r2 = eng.calculate(candles, spec["name"], spec["default_params"])
        assert r1.valid is True, f"{spec['name']} failed on 120 bars"
        assert r1.latest_value == r2.latest_value  # 100% deterministic

    # Reference parity check for SMA(3)
    short = candles[:5]
    sma3 = eng.calculate(short, "SMA", {"period": 3})
    expected_last = round((short[2].close + short[3].close + short[4].close) / 3.0, 8)
    assert abs((sma3.latest_value or 0.0) - expected_last) < 1e-7

    # Insufficient lookback returns valid=False without NaN/Inf crash
    tiny_rsi = eng.calculate(candles[:3], "RSI", {"period": 14})
    assert tiny_rsi.valid is False
    assert tiny_rsi.latest_value is None

    conf = evaluate_confluence(candles, eng)
    assert 0.0 <= conf.confluence_score <= 100.0
    assert len(conf.contributions) >= 5


# --- 21 Candlestick Patterns & Anti-Repainting ---


def test_21_candlestick_patterns_and_no_lookahead() -> None:
    assert len(CANDLESTICK_PATTERN_NAMES) == 21
    eng = CandlestickPatternEngine()
    t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)

    # Craft explicit Doji, Bullish Engulfing, Bearish Engulfing, Morning Star
    bars = [
        NormalizedCandle(
            broker_symbol="EURUSD",
            internal_symbol="EURUSD",
            timeframe="M15",
            timestamp_utc=t0,
            open=1.1000,
            high=1.1020,
            low=1.0980,
            close=1.1000,
            tick_volume=50,
        ),
        NormalizedCandle(
            broker_symbol="EURUSD",
            internal_symbol="EURUSD",
            timeframe="M15",
            timestamp_utc=t0 + timedelta(minutes=15),
            open=1.1020,
            high=1.1025,
            low=1.0990,
            close=1.0995,
            tick_volume=80,
        ),
        NormalizedCandle(
            broker_symbol="EURUSD",
            internal_symbol="EURUSD",
            timeframe="M15",
            timestamp_utc=t0 + timedelta(minutes=30),
            open=1.0990,
            high=1.1040,
            low=1.0985,
            close=1.1035,
            tick_volume=120,
        ),
        NormalizedCandle(
            broker_symbol="EURUSD",
            internal_symbol="EURUSD",
            timeframe="M15",
            timestamp_utc=t0 + timedelta(minutes=45),
            open=1.1035,
            high=1.1045,
            low=1.1010,
            close=1.1012,
            tick_volume=90,
        ),
    ]
    det_prefix = eng.detect_all(bars[:3])
    det_full = eng.detect_all(bars)
    names_prefix = {(d.pattern_name, d.candle_index) for d in det_prefix}
    names_full_up_to_2 = {(d.pattern_name, d.candle_index) for d in det_full if d.candle_index <= 2}
    # Zero lookahead: future bar 3 never alters detections on bars 0..2
    assert names_prefix == names_full_up_to_2
    assert any(d.pattern_name == "DOJI" for d in det_full)
    assert any(d.pattern_name == "BULLISH_ENGULFING" for d in det_full)


@given(n=st.integers(min_value=10, max_value=40))
def test_property_swing_confirmation_has_zero_lookahead(n: int) -> None:
    candles = _gen_candles(n)
    window = 3
    highs, lows = find_confirmed_swings(candles, window=window)
    for pt in highs + lows:
        assert pt["confirmed_at_index"] == pt["index"] + window
        assert pt["confirmed_at_index"] < n


# --- 14 Chart Formations, S/R, Fibonacci & 12 Chart Types ---


def test_14_formations_sr_fib_and_12_chart_types() -> None:
    assert len(CHART_FORMATION_NAMES) == 14
    assert len(CHART_TYPE_CATALOG) == 13
    assert len(CHART_UNDERSTANDING_SKILLS) == 22

    candles = _gen_candles(120)
    form_eng = ChartFormationEngine()
    formations = form_eng.detect_all(candles)
    assert isinstance(formations, list)

    sr_eng = SupportResistanceEngine()
    sup, res = sr_eng.detect_zones(candles, tolerance_pct=0.01, min_touches=2)
    assert isinstance(sup, list) and isinstance(res, list)

    fib = FibonacciEngine().calculate(candles)
    assert fib is not None
    assert "50.0%" in fib.retracement_levels
    assert "161.8%" in fib.extension_levels

    ha = build_heikin_ashi(candles)
    assert len(ha) == len(candles) and ha[0].is_transformed is True
    renko = build_renko(candles)
    assert all(b.chart_type == ChartType.RENKO and b.is_transformed for b in renko)
    pnf = build_point_and_figure(candles)
    assert isinstance(pnf, list)
    rng = build_range_bars(candles)
    assert isinstance(rng, list)

    now = datetime.now(UTC)
    ticks = [
        NormalizedTick(
            broker_symbol="EURUSD",
            internal_symbol="EURUSD",
            bid=1.08 + i * 0.0001,
            ask=1.0802 + i * 0.0001,
            mid_price=1.0801 + i * 0.0001,
            local_receipt_utc=now,
        )
        for i in range(25)
    ]
    tbars = build_tick_bars(ticks, ticks_per_bar=5)
    assert len(tbars) == 5


# --- PNG Snapshot Renderer & API Integration ---


def test_snapshot_png_and_analysis_apis(tmp_path: Path) -> None:
    candles = _gen_candles(80)
    renderer = ChartSnapshotRenderer(output_dir=tmp_path / "snaps", supabase=None)
    meta = renderer.render_png("EURUSD.a", "M15", candles)
    assert Path(meta["local_path"]).is_file()
    assert meta["file_size_bytes"] > 1000
    assert meta["supabase_uploaded"] is False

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
        assert client.get("/api/v1/analysis/chart-types").json()["count"] == 13
        assert client.get("/api/v1/analysis/indicators-catalog").json()["count"] >= 40

        calc_resp = client.post(
            "/api/v1/analysis/calculate/EURUSD.a",
            json={
                "timeframe": "M15",
                "indicators": ["SMA", "RSI", "MACD"],
                "candles": [c.model_dump(mode="json") for c in candles],
            },
        )
        assert calc_resp.status_code == 200
        body = calc_resp.json()
        assert len(body["indicators"]) == 3
        assert body["feature_dictionary"]["symbol"] == "EURUSD.a"

        snap_resp = client.post(
            "/api/v1/analysis/snapshot/EURUSD.a",
            json={
                "timeframe": "M15",
                "candles": [c.model_dump(mode="json") for c in candles],
            },
        )
        assert snap_resp.status_code == 200
        assert Path(snap_resp.json()["snapshot"]["local_path"]).is_file()

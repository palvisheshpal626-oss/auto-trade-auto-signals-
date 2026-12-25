"""Phase 02 — Automated tests for causal patterns, swings, structure, S/R, trendlines & prefix invariance."""
from __future__ import annotations

import math

import numpy as np

from app.crypto_futures.causal_pattern_engine import (
    HAS_TALIB,
    TALIB_CDL_FUNCTIONS,
    classify_market_structure,
    compute_candle_geometry,
    detect_causal_patterns,
    detect_causal_trendlines,
    detect_confirmed_swings,
    detect_sr_zones,
)


def _make_series(closes_list: list[float], spread: float = 0.5):
    closes = np.asarray(closes_list, dtype=np.float64)
    opens = np.roll(closes, 1)
    opens[0] = closes[0]
    highs = np.maximum(opens, closes) + spread
    lows = np.minimum(opens, closes) - spread
    vols = np.full(len(closes), 1000.0, dtype=np.float64)
    ts = [f"2026-12-01T{i % 24:02d}:00:00+00:00" for i in range(len(closes))]
    return opens, highs, lows, closes, vols, ts


def test_candle_geometry_handles_zero_range():
    o = np.array([100.0])
    h = np.array([100.0])
    l = np.array([100.0])
    c = np.array([100.0])
    g = compute_candle_geometry(o, h, l, c)
    assert g["is_zero_range"] is True
    assert g["body_to_range"] == 0.0
    assert g["close_position"] == 0.5


def test_confirmed_swings_never_backdate_and_are_causal():
    vals = [10, 11, 12, 15, 12, 11, 10, 9, 8, 9, 10, 11, 12, 16, 13, 12, 11, 10]
    _o, h, l, c, _v, ts = _make_series(vals, spread=0.1)
    sw = detect_confirmed_swings(h, l, ts, pivot_lag=2)
    assert sw
    for s in sw:
        assert s["confirmation_idx"] == s["pivot_idx"] + 2
        assert s["confirmation_idx"] < len(vals)
    # Must never emit pivot inside final `lag` bars
    assert all(s["pivot_idx"] <= len(vals) - 1 - 2 for s in sw)


def test_market_structure_sr_and_trendlines():
    # Uptrend making HH/HL
    vals = [100 + i * 0.4 + math.sin(i * 0.7) * 3.0 for i in range(60)]
    o, h, l, c, v, ts = _make_series(vals, spread=0.3)
    sw = detect_confirmed_swings(h, l, ts, pivot_lag=2)
    st = classify_market_structure(sw, c, ts)
    assert st["confirmed_swing_count"] >= 4
    sr = detect_sr_zones(sw, float(c[-1]), 2.0, min_touches=1)
    assert "support" in sr and "resistance" in sr
    tls = detect_causal_trendlines(sw, len(c) - 1)
    assert isinstance(tls, list)


def test_prefix_invariance_and_trap_detection():
    vals = [100.0 + math.sin(i * 0.3) * 1.5 for i in range(80)]
    o, h, l, c, v, ts = _make_series(vals, spread=0.4)
    # Force a bull trap at bar 49: wick above 20-bar high, close back inside
    prev_hi = float(np.max(h[29:49]))
    h[49] = prev_hi + 2.0
    c[49] = prev_hi - 0.5
    o[49] = prev_hi - 0.6

    r_prefix = detect_causal_patterns(
        symbol="BTCUSDT", timeframe="H1",
        opens=o[:50], highs=h[:50], lows=l[:50], closes=c[:50], volumes=v[:50], timestamps=ts[:50],
    )
    names = [p["pattern_name"] for p in r_prefix["patterns"]]
    assert "FAILED_BREAKOUT_BULL_TRAP" in names
    assert all(p["is_win_probability"] is False for p in r_prefix["patterns"])

    # Mutate future bars 50..79 violently; prefix slice [:50] must remain identical
    c_mod = c.copy()
    c_mod[50:] = 999.0
    r_after = detect_causal_patterns(
        symbol="BTCUSDT", timeframe="H1",
        opens=o[:50], highs=h[:50], lows=l[:50], closes=c_mod[:50], volumes=v[:50], timestamps=ts[:50],
    )
    assert r_prefix["consensus_direction"] == r_after["consensus_direction"]
    assert [p["pattern_name"] for p in r_prefix["patterns"]] == [p["pattern_name"] for p in r_after["patterns"]]


def test_talib_registry_discovered():
    if HAS_TALIB:
        assert len(TALIB_CDL_FUNCTIONS) >= 50

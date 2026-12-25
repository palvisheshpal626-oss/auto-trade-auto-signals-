"""Phase 03 — Deterministic tests for SMC intelligence (liquidity, sweeps, FVG, OB, dealing range, prefix invariance)."""
from __future__ import annotations

import math

import numpy as np

from app.crypto_futures.smc_intelligence import (
    analyze_smc,
    compute_dealing_range,
    detect_displacement,
    detect_fvgs_and_bpr,
    detect_liquidity_map,
    detect_liquidity_sweeps,
    detect_order_blocks_and_breakers,
)


def _synth_ohlcv(n: int = 80):
    closes = np.array([100.0 + math.sin(i * 0.35) * 4.0 + i * 0.05 for i in range(n)], dtype=np.float64)
    opens = np.roll(closes, 1)
    opens[0] = closes[0]
    highs = np.maximum(opens, closes) + 0.6
    lows = np.minimum(opens, closes) - 0.6
    vols = np.full(n, 1000.0, dtype=np.float64)
    ts = [f"2026-12-01T{i % 24:02d}:00:00+00:00" for i in range(n)]
    return opens, highs, lows, closes, vols, ts


def test_fvg_detection_and_fill_tracking():
    o, h, l, c, v, ts = _synth_ohlcv(40)
    # Force bullish 3-candle FVG at bar 30: low[30] > high[28]
    h[28] = 100.0
    l[28] = 99.0
    o[29], c[29], h[29], l[29] = 100.0, 104.0, 104.2, 99.8
    l[30] = 103.0
    h[30] = 105.0
    c[30] = 104.5
    # Keep bars 31..39 above 103 so FVG stays OPEN
    l[31:] = 103.5
    h[31:] = 106.0
    c[31:] = 105.0
    atr = np.full(40, 1.0, dtype=np.float64)
    res = detect_fvgs_and_bpr("BTCUSDT", "H1", h, l, c, ts, atr, lookback=20)
    assert res["total_detected"] >= 1
    assert any(f["direction"] == "BULLISH" and f["state"] == "OPEN" for f in res["active_open"])


def test_liquidity_map_and_sweep_vs_breakout():
    swings = [
        {"type": "SWING_HIGH", "pivot_idx": 10, "pivot_ts": "2026-12-01T10:00:00Z", "confirmation_idx": 13, "confirmation_ts": "2026-12-01T13:00:00Z", "price": 110.0},
        {"type": "SWING_HIGH", "pivot_idx": 20, "pivot_ts": "2026-12-01T20:00:00Z", "confirmation_idx": 23, "confirmation_ts": "2026-12-01T23:00:00Z", "price": 110.05},
        {"type": "SWING_LOW", "pivot_idx": 15, "pivot_ts": "2026-12-01T15:00:00Z", "confirmation_idx": 18, "confirmation_ts": "2026-12-01T18:00:00Z", "price": 95.0},
    ]
    lm = detect_liquidity_map(swings, 102.0, 2.0)
    assert lm["source_taxonomy"] == "INFERRED_PRICE_ACTION_LIQUIDITY"
    assert lm["nearest_bsl"]["liquidity_type"] == "EQH"

    # Wick above 110.05, close below 110.05 -> CONFIRMED_SWEEP
    sw_ev = detect_liquidity_sweeps(swings, np.array([109.0, 111.5]), np.array([100.0, 108.0]), np.array([108.0, 109.2]), ["t0", "t1"], 2.0)
    assert sw_ev and sw_ev[0]["state"] == "CONFIRMED_SWEEP"
    assert sw_ev[0]["direction"] == "BEARISH"


def test_dealing_range_and_ote_anchors():
    swings = [
        {"type": "SWING_HIGH", "confirmation_ts": "t1", "price": 200.0},
        {"type": "SWING_LOW", "confirmation_ts": "t2", "price": 100.0},
    ]
    dr = compute_dealing_range(swings, 120.0)
    assert dr["status"] == "VALID"
    assert dr["equilibrium"] == 150.0
    assert dr["zone"] == "EXTREME_DISCOUNT"
    assert dr["bullish_ote_zone"] == [121.0, 138.0]


def test_smc_prefix_invariance_and_safety_locks():
    o, h, l, c, v, ts = _synth_ohlcv(100)
    r1 = analyze_smc(symbol="BTCUSDT", timeframe="H1", opens=o[:60], highs=h[:60], lows=l[:60], closes=c[:60], volumes=v[:60], timestamps=ts[:60])
    c_mod = c.copy()
    c_mod[60:] = 9999.0
    r2 = analyze_smc(symbol="BTCUSDT", timeframe="H1", opens=o[:60], highs=h[:60], lows=l[:60], closes=c_mod[:60], volumes=v[:60], timestamps=ts[:60])
    assert r1["structure"]["structure_tag"] == r2["structure"]["structure_tag"]
    assert r1["dealing_range"] == r2["dealing_range"]
    assert r1["is_win_probability"] is False
    assert r1["execution_allowed"] is False

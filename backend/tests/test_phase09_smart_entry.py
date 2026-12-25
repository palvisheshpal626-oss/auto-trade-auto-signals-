"""Phase 09 deterministic unit tests — smart entry & false breakout prevention."""
from __future__ import annotations

import numpy as np

from app.crypto_futures.smart_entry_engine import (
    ENTRY_STRATEGY_REGISTRY,
    MIN_REWARD_RISK,
    SMART_ENTRY_VERSION,
    check_price_extension,
    detect_market_traps,
    evaluate_breakout_context,
    evaluate_retest_state,
    evaluate_smart_entry,
    simulate_conservative_limit_fill,
)


def _base_bars(n: int = 50, base: float = 100.0):
    o = np.full(n, base, dtype=np.float64)
    h = np.full(n, base + 1.0, dtype=np.float64)
    l = np.full(n, base - 1.0, dtype=np.float64)
    c = np.full(n, base + 0.1, dtype=np.float64)
    v = np.full(n, 1000.0, dtype=np.float64)
    return o, h, l, c, v


def test_phase09_entry_registry_and_safety():
    assert len(ENTRY_STRATEGY_REGISTRY) == 16
    assert len({r["id"] for r in ENTRY_STRATEGY_REGISTRY}) == 16
    assert all(r["execution_permission"] == "SHADOW_ONLY" for r in ENTRY_STRATEGY_REGISTRY)
    assert MIN_REWARD_RISK == 1.80


def test_phase09_confirmed_breakout_vs_weak_risk():
    o, h, l, c, v = _base_bars()
    # Strong confirmed upside breakout
    o[-1], h[-1], l[-1], c[-1], v[-1] = 100.8, 103.5, 100.7, 103.3, 2200.0
    strong = evaluate_breakout_context(o, h, l, c, v)
    assert strong["state"] == "CONFIRMED_BREAKOUT"
    assert strong["direction"] == "LONG"
    assert strong["is_win_probability"] is False

    # Weak breakout with big upper wick & low volume
    o[-1], h[-1], l[-1], c[-1], v[-1] = 100.8, 104.0, 100.7, 101.2, 800.0
    weak = evaluate_breakout_context(o, h, l, c, v)
    assert weak["state"] == "WEAK_BREAKOUT_RISK"


def test_phase09_bull_and_bear_trap_detection():
    _, h, l, c, _ = _base_bars()
    # Bull trap confirmed: bar -2 closed above 101, bar -1 closed back below 101
    h[-2], c[-2] = 102.5, 102.0
    h[-1], c[-1] = 102.2, 100.2
    bt = detect_market_traps(h, l, c)
    assert bt["bull_trap"] == "BULL_TRAP_CONFIRMED"

    _, h2, l2, c2, _ = _base_bars()
    l2[-2], c2[-2] = 97.5, 98.0
    l2[-1], c2[-1] = 97.8, 99.8
    brt = detect_market_traps(h2, l2, c2)
    assert brt["bear_trap"] == "BEAR_TRAP_CONFIRMED"


def test_phase09_anti_chase_extension_guard():
    o, h, l, c, _ = _base_bars()
    c[-1] = 112.0
    h[-1] = 112.5
    ext = check_price_extension(c, h, l, direction="LONG", max_ema_atr=2.0)
    assert ext["state"] == "ENTRY_TOO_LATE"


def test_phase09_conservative_limit_fill_no_mere_touch():
    highs = np.array([101.0, 101.0, 101.0])
    lows = np.array([100.0, 100.0, 100.0])  # touches 100.0 exact, no penetration!
    res = simulate_conservative_limit_fill(direction="LONG", limit_price=100.0, highs=highs, lows=lows, start_idx=0, validity_bars=3, min_penetration_bps=2.0)
    assert res["status"] == "ENTRY_EXPIRED"
    lows2 = np.array([100.0, 99.90, 100.0])  # penetrates 10 bps > 2 bps
    res2 = simulate_conservative_limit_fill(direction="LONG", limit_price=100.0, highs=highs, lows=lows2, start_idx=0, validity_bars=3, min_penetration_bps=2.0)
    assert res2["status"] == "SHADOW_FILLED"
    assert res2["bars_to_fill"] == 2


def test_phase09_retest_and_full_smart_entry_safety():
    o, h, l, c, v = _base_bars()
    h[-1], l[-1], c[-1] = 102.0, 100.9, 101.6
    assert evaluate_retest_state(direction="LONG", boundary=101.0, highs=h, lows=l, closes=c, atr=1.0) == "RETEST_CONFIRMED"
    candles = [{"open": float(o[i]), "high": float(h[i]), "low": float(l[i]), "close": float(c[i]), "volume": float(v[i])} for i in range(len(c))]
    out = evaluate_smart_entry(symbol="BTCUSDT", timeframe="H1", candles=candles)
    assert out["version"] == SMART_ENTRY_VERSION
    assert out["execution_allowed"] is False
    assert out["is_win_probability"] is False

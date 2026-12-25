"""Phase 04 — Deterministic tests for causal MTF as-of synchronization, pullbacks, conflicts & safety locks."""
from __future__ import annotations

import math

from app.crypto_futures.mtf_intelligence import (
    analyze_top_down_mtf,
    as_of_sync_candles,
)


def _bars(start_ms: int, step_ms: int, n: int, slope: float = 1.0, start_px: float = 100.0):
    out = []
    for i in range(n):
        c = start_px + i * slope + math.sin(i * 0.4) * 0.5
        o = c - slope * 0.5
        oms = start_ms + i * step_ms
        cms = oms + step_ms - 1
        out.append({
            "open_time_ms": oms,
            "close_time_ms": cms,
            "timestamp_utc": f"t_{i}",
            "open": o,
            "high": max(o, c) + 0.5,
            "low": min(o, c) - 0.5,
            "close": c,
            "volume": 1000.0,
            "is_closed": True,
        })
    return out


def test_as_of_sync_excludes_developing_htf_candles():
    h4 = _bars(0, 14_400_000, 10)  # each bar 4h
    # At decision_ts = 10h15m, only bars closed at 4h and 8h are allowed (NOT the 8h-12h bar!)
    decision_ms = int(10.25 * 3_600_000)
    synced = as_of_sync_candles(h4, decision_ms)
    assert len(synced) == 2
    assert all(int(b["close_time_ms"]) <= decision_ms for b in synced)


def test_pullback_vs_strong_alignment_and_safety_locks():
    base_ms = 0
    decision_ms = 60 * 86_400_000
    d1 = _bars(base_ms, 86_400_000, 55, slope=2.0, start_px=100.0)
    h4 = _bars(decision_ms - 55 * 14_400_000, 14_400_000, 55, slope=0.5, start_px=180.0)
    h1 = _bars(decision_ms - 55 * 3_600_000, 3_600_000, 55, slope=-0.2, start_px=220.0)
    m15 = _bars(decision_ms - 55 * 900_000, 900_000, 55, slope=-0.1, start_px=210.0)

    res = analyze_top_down_mtf(
        symbol="BTCUSDT",
        candles_by_tf={"D1": d1, "H4": h4, "H1": h1, "M15": m15},
        decision_ts_ms=decision_ms,
        style="INTRADAY",
    )
    assert res["alignment_state"] == "PULLBACK_ALIGNMENT"
    assert res["analytical_direction"] == "WAIT"
    assert res["is_win_probability"] is False
    assert res["execution_allowed"] is False

    # Now all bullish -> STRONG_ALIGNMENT LONG
    h1_up = _bars(decision_ms - 55 * 3_600_000, 3_600_000, 55, slope=0.2, start_px=190.0)
    m15_up = _bars(decision_ms - 55 * 900_000, 900_000, 55, slope=0.1, start_px=200.0)
    res_up = analyze_top_down_mtf(
        symbol="ETHUSDT",
        candles_by_tf={"D1": d1, "H4": h4, "H1": h1_up, "M15": m15_up},
        decision_ts_ms=decision_ms,
        style="INTRADAY",
    )
    assert res_up["alignment_state"] == "STRONG_ALIGNMENT"
    assert res_up["analytical_direction"] == "LONG"
    assert res_up["execution_allowed"] is False

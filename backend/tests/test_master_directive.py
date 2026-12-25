"""Unit tests for Master Directive components (settlement replay, adaptive TTL, 28F features)."""
from __future__ import annotations

import math

import pytest

from app.crypto_futures.master_settlement import _calc_metrics, _replay_signal_bars
from app.crypto_futures.signal_store import compute_adaptive_ttl_hours


def test_adaptive_ttl_hours_scales_by_timeframe_and_strategy():
    assert compute_adaptive_ttl_hours("M15", "CF_MOMENTUM") == 8.0
    assert compute_adaptive_ttl_hours("M15", "CF_TREND_FOLLOWING") == 12.0
    assert compute_adaptive_ttl_hours("H1", "CF_MOMENTUM") == 24.0
    assert compute_adaptive_ttl_hours("H1", "CF_PULLBACK_CONTINUATION") == 48.0
    assert compute_adaptive_ttl_hours("H4", "CF_TREND_FOLLOWING") == 120.0
    assert compute_adaptive_ttl_hours("D1", "CF_TREND_FOLLOWING") == 336.0
    assert compute_adaptive_ttl_hours("H1", "CF_LIQUIDITY_SWEEP") < compute_adaptive_ttl_hours("H1", "CF_MTF_CONFLUENCE")


def _bar(open_ms: int, o: float, h: float, lo: float, c: float, closed: bool = True) -> dict:
    return {
        "open_time_ms": open_ms,
        "close_time_ms": open_ms + 900_000,
        "open": o,
        "high": h,
        "low": lo,
        "close": c,
        "volume": 100.0,
        "is_closed": closed,
    }


def _sig(direction: str = "LONG") -> dict:
    if direction == "LONG":
        return {
            "candle_timestamp_utc": "2026-12-23T00:00:00+00:00",
            "direction": "LONG",
            "entry_ref": 100.0,
            "entry_low": 99.5,
            "entry_high": 100.5,
            "stop_loss": 95.0,
            "tp1": 107.5,
            "tp2": 112.5,
            "risk_reward_tp1": 1.5,
            "risk_reward_tp2": 2.5,
            "estimated_total_cost_r": 0.05,
        }
    return {
        "candle_timestamp_utc": "2026-12-23T00:00:00+00:00",
        "direction": "SHORT",
        "entry_ref": 100.0,
        "entry_low": 99.5,
        "entry_high": 100.5,
        "stop_loss": 105.0,
        "tp1": 92.5,
        "tp2": 87.5,
        "risk_reward_tp1": 1.5,
        "risk_reward_tp2": 2.5,
        "estimated_total_cost_r": 0.05,
    }


def test_replay_missed_tp2_win_long():
    sig = _sig("LONG")
    t0 = 1797984000_000  # 2026-12-23T00:00:00Z
    bars = [
        _bar(t0, 100, 101, 99, 100),  # same bar as signal -> ignored
        _bar(t0 + 900_000, 100, 108, 99.8, 107.5),  # hits TP1
        _bar(t0 + 1800_000, 107.5, 113.0, 107.0, 112.8),  # hits TP2
    ]
    res = _replay_signal_bars(sig, bars, t0 + 14_400_000)
    assert res["status"] == "MISSED_TP2_WIN"
    assert res["hit_tp1"] == 1 and res["hit_tp2"] == 1 and res["hit_sl"] == 0
    assert math.isclose(res["gross_r"], 2.0, rel_tol=1e-4)
    assert math.isclose(res["net_r_1x"], 1.95, rel_tol=1e-4)
    assert math.isclose(res["net_r_2x"], 1.90, rel_tol=1e-4)


def test_replay_same_bar_sl_and_tp_resolves_conservatively_to_sl():
    sig = _sig("SHORT")
    t0 = 1797984000_000
    bars = [
        _bar(t0 + 900_000, 100, 106.0, 86.0, 99.0),  # hits BOTH SL and TP2
    ]
    res = _replay_signal_bars(sig, bars, t0 + 14_400_000)
    assert res["status"] == "MISSED_SL_LOSS"
    assert res["hit_sl"] == 1 and res["hit_tp2"] == 0
    assert math.isclose(res["gross_r"], -1.0, rel_tol=1e-4)
    assert math.isclose(res["net_r_1x"], -1.05, rel_tol=1e-4)


def test_replay_time_exit_and_empty_data():
    sig = _sig("LONG")
    t0 = 1797984000_000
    res_empty = _replay_signal_bars(sig, [], t0 + 14_400_000)
    assert res_empty["status"] == "DATA_UNAVAILABLE"

    bars = [_bar(t0 + 900_000, 100, 102, 99, 101.5)]
    res_mtm = _replay_signal_bars(sig, bars, t0 + 14_400_000)
    assert res_mtm["status"] == "TIME_EXIT_PROFIT"
    assert math.isclose(res_mtm["gross_r"], 0.3, rel_tol=1e-4)


def test_calc_metrics_exact():
    m = _calc_metrics([1.0, -0.5, 2.0, -1.0])
    assert m["n"] == 4
    assert m["wins"] == 2 and m["losses"] == 2
    assert m["win_rate_pct"] == 50.0
    assert math.isclose(m["total_r"], 1.5, rel_tol=1e-4)
    assert math.isclose(m["profit_factor"], 2.0, rel_tol=1e-3)
    assert math.isclose(m["max_dd_r"], 1.0, rel_tol=1e-4)


def test_list_open_signal_pairs_exists_and_returns_list(tmp_path):
    from app.crypto_futures.signal_store import FuturesSignalStore
    from app.persistence.sqlite_store import SQLiteStore

    sq = SQLiteStore(tmp_path / "test.db")
    store = FuturesSignalStore(sq)
    assert store.list_open_signal_pairs(max_pairs=10) == []


def test_ws_backoff_uses_random_jitter():
    from pathlib import Path
    src = Path(r"E:\AI tool for tr\backend\app\crypto_futures\data_engine.py").read_text(encoding="utf-8")
    assert "random.uniform(0.75, 1.25)" in src


def test_engine_has_open_signal_candle_fetch_and_regime_guard():
    from pathlib import Path
    src = Path(r"E:\AI tool for tr\backend\app\crypto_futures\engine.py").read_text(encoding="utf-8")
    assert "list_open_signal_pairs" in src
    assert "Counter-trend LONG blocked" in src
    assert "Counter-trend SHORT blocked" in src


def test_fast_backtester_honors_params_max_hold_bars():
    from datetime import UTC, datetime, timedelta
    import math
    from app.crypto_futures.fast_backtester import precompute_causal_features, simulate_slice_fast
    from app.crypto_futures.models import FuturesCandle

    # Build synthetic steadily rising series with slight noise so trades trigger and hold differently
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    candles = []
    px = 100.0
    for i in range(250):
        px = 100.0 + i * 0.25 + math.sin(i * 0.3) * 0.4
        candles.append(
            FuturesCandle(
                symbol="TESTUSDT",
                timeframe="H1",
                open_time_ms=int((t0 + timedelta(hours=i)).timestamp() * 1000),
                close_time_ms=int((t0 + timedelta(hours=i + 1)).timestamp() * 1000) - 1,
                timestamp_utc=(t0 + timedelta(hours=i)).isoformat(),
                open=px - 0.1,
                high=px + 0.5,
                low=px - 0.4,
                close=px,
                volume=1000.0 + (i % 7) * 500.0,
                quote_volume=(1000.0 + (i % 7) * 500.0) * px,
                trades=120,
                taker_buy_base_volume=520.0,
                taker_buy_quote_volume=520.0 * px,
                is_closed=True,
            )
        )
    f = precompute_causal_features(candles)
    tr_short = simulate_slice_fast("CF_TREND_FOLLOWING", candles, f, start_idx=65, end_idx=240, params={"max_hold_bars": 2})
    tr_long = simulate_slice_fast("CF_TREND_FOLLOWING", candles, f, start_idx=65, end_idx=240, params={"max_hold_bars": 48})
    assert tr_short and tr_long
    assert max(t["hold_hours"] for t in tr_short) <= 3.0
    assert any(t["hold_hours"] > 3.0 for t in tr_long)



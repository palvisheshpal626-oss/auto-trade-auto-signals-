"""Phase 06 deterministic unit tests — causal market regime detection engine."""
from __future__ import annotations

import numpy as np

from app.crypto_futures.regime_intelligence import (
    PRIMARY_REGIME_LABELS,
    REGIME_ENGINE_VERSION,
    apply_transition_hysteresis,
    causal_hmm_filtered_posterior,
    classify_market_regime,
)


def _synth_trend_candles(n: int = 180, slope: float = 0.004, noise: float = 0.001, seed: int = 7) -> list[dict]:
    rng = np.random.default_rng(seed)
    px = 100.0
    out = []
    for i in range(n):
        ret = slope + float(rng.normal(0.0, noise))
        o = px
        c = px * (1.0 + ret)
        h = max(o, c) * (1.0 + abs(float(rng.normal(0.001, 0.0005))))
        l = min(o, c) * (1.0 - abs(float(rng.normal(0.001, 0.0005))))
        out.append({"open": o, "high": h, "low": l, "close": c, "volume": 1000.0 + i * 2.0, "timestamp_utc": f"2026-01-01T{i % 24:02d}:00:00Z"})
        px = c
    return out


def _synth_chop_candles(n: int = 180, amp: float = 0.012, seed: int = 11) -> list[dict]:
    rng = np.random.default_rng(seed)
    out = []
    base = 100.0
    for i in range(n):
        sign = 1.0 if (i % 2 == 0) else -1.0
        o = base + sign * (-amp * base * 0.4)
        c = base + sign * (amp * base * 0.6) + float(rng.normal(0, 0.1))
        h = max(o, c) + amp * base * 0.5
        l = min(o, c) - amp * base * 0.5
        out.append({"open": o, "high": h, "low": l, "close": c, "volume": 1200.0, "timestamp_utc": f"2026-01-01T{i % 24:02d}:00:00Z"})
    return out


def test_phase06_version_and_safety_locks():
    candles = _synth_trend_candles()
    res = classify_market_regime(symbol="BTCUSDT", timeframe="H1", candles=candles, enable_hmm=False)
    assert res["version"] == REGIME_ENGINE_VERSION
    assert res["primary_regime"] in PRIMARY_REGIME_LABELS
    assert res["is_win_probability"] is False
    assert res["execution_allowed"] is False


def test_phase06_explicit_uncertain_data_reasons():
    empty = classify_market_regime(symbol="BTCUSDT", timeframe="H1", candles=[])
    assert empty["primary_regime"] == "DATA_UNAVAILABLE"
    assert "MISSING_DATA" in empty["uncertain_reasons"]

    stale = classify_market_regime(symbol="BTCUSDT", timeframe="H1", candles=_synth_trend_candles(100), is_stale=True)
    assert stale["primary_regime"] == "STALE_MARKET_DATA"
    assert "STALE_DATA" in stale["uncertain_reasons"]

    short = classify_market_regime(symbol="BTCUSDT", timeframe="H1", candles=_synth_trend_candles(20))
    assert short["primary_regime"] == "INSUFFICIENT_HISTORY"
    assert "INSUFFICIENT_HISTORY" in short["uncertain_reasons"]


def test_phase06_trend_vs_choppy_distinction():
    up = classify_market_regime(symbol="BTCUSDT", timeframe="H1", candles=_synth_trend_candles(slope=0.005, noise=0.0008), enable_hmm=False)
    dn = classify_market_regime(symbol="BTCUSDT", timeframe="H1", candles=_synth_trend_candles(slope=-0.005, noise=0.0008), enable_hmm=False)
    ch = classify_market_regime(symbol="BTCUSDT", timeframe="H1", candles=_synth_chop_candles(), enable_hmm=False)
    assert up["primary_regime"] in ("STRONG_TREND_UP", "TREND_UP")
    assert dn["primary_regime"] in ("STRONG_TREND_DOWN", "TREND_DOWN")
    assert ch["dimensions"]["structure"] in ("CHOPPY_WHIPSAW", "RANGE_BOUND")
    assert ch["strategy_suitability"]["trend_following"] is False


def test_phase06_hysteresis_suppresses_flicker():
    seq = ["RANGING", "TREND_UP", "RANGING", "TREND_UP", "TREND_UP", "TREND_UP", "RANGING"]
    out = apply_transition_hysteresis(seq, min_confirm_bars=3)
    assert out["raw_flips"] == 4
    assert out["confirmed_flips"] == 1
    assert out["active_label"] == "TREND_UP"


def test_phase06_hmm_causal_forward_filter_prefix_invariant():
    rng = np.random.default_rng(123)
    feats = rng.normal(0.0, 0.01, size=(180, 2))
    feats_future_shock = feats.copy()
    feats_future_shock[140:] = feats_future_shock[140:] * 50.0
    a = causal_hmm_filtered_posterior(feats[:140], n_states=3, fit_end=90, seed=42)
    b = causal_hmm_filtered_posterior(feats_future_shock[:140], n_states=3, fit_end=90, seed=42)
    assert a["status"] == "OK"
    assert a["mode"] == "CAUSAL_FORWARD_FILTERED_ONLY"
    assert a["filtered_posterior"] == b["filtered_posterior"]
    assert abs(sum(a["filtered_posterior"].values()) - 1.0) < 0.01


def test_phase06_ood_detection_flags_extreme_shock():
    candles = _synth_trend_candles(n=180, slope=0.001, noise=0.001, seed=5)
    # Inject extreme 15% single-bar shock on the last bar
    last = dict(candles[-1])
    last["close"] = last["open"] * 1.15
    last["high"] = last["close"] * 1.01
    last["volume"] = 50_000.0
    candles[-1] = last
    res = classify_market_regime(symbol="BTCUSDT", timeframe="H1", candles=candles, enable_hmm=False)
    assert res["ood_check"]["is_ood"] is True
    assert res["primary_regime"] == "OUT_OF_DISTRIBUTION_STRESS"
    assert "OUT_OF_DISTRIBUTION" in res["uncertain_reasons"]

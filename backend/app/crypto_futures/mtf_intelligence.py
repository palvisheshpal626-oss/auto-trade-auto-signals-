"""Phase 04 — Unified Causal Multi-Timeframe & Top-Down Market Intelligence Engine.

Reuses verified Phase 02 (`causal_pattern_engine.py`) and Phase 03
(`smc_intelligence.py`) components — zero duplicate math.

Strict guarantees:
- As-of closed-candle synchronization: at decision time `decision_ts_ms`, ONLY
  candles whose `close_time_ms <= decision_ts_ms` are visible. Developing H4/D1
  candles are NEVER leaked into lower-timeframe decisions.
- Pullback vs conflict separation: an M15 bearish correction inside a D1/H4
  bullish trend is classified as `PULLBACK_ALIGNMENT`, not an instant SELL.
- Alignment scores are strictly analytical metrics (`is_win_probability = False`).
- Safety locks preserved: `execution_allowed = False`.
"""
from __future__ import annotations

import hashlib
from typing import Any

import numpy as np

from app.crypto_futures.causal_pattern_engine import _atr_array, detect_causal_patterns
from app.crypto_futures.smc_intelligence import analyze_smc

MTF_ENGINE_VERSION = "cf-causal-mtf-v4.0.0"

STYLE_WEIGHTS: dict[str, dict[str, float]] = {
    "SWING": {"D1": 0.35, "H4": 0.30, "H1": 0.25, "M15": 0.10},
    "INTRADAY": {"D1": 0.10, "H4": 0.30, "H1": 0.35, "M15": 0.25},
    "SCALPING": {"D1": 0.05, "H4": 0.15, "H1": 0.30, "M15": 0.50},
}


def as_of_sync_candles(
    candles: list[dict[str, Any]],
    decision_ts_ms: int,
) -> list[dict[str, Any]]:
    """Return strictly closed candles whose `close_time_ms <= decision_ts_ms`."""
    out = [
        c for c in candles
        if bool(c.get("is_closed", True)) and int(c["close_time_ms"]) <= int(decision_ts_ms)
    ]
    out.sort(key=lambda x: int(x["open_time_ms"]))
    return out


def _ema(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.empty(n, dtype=np.float64)
    if n == 0:
        return out
    alpha = 2.0 / (period + 1.0)
    out[0] = float(arr[0])
    for i in range(1, n):
        out[i] = alpha * float(arr[i]) + (1.0 - alpha) * out[i - 1]
    return out


def analyze_single_timeframe_snapshot(
    *,
    symbol: str,
    timeframe: str,
    candles: list[dict[str, Any]],
    provider: str = "binance_futures_public",
    market_type: str = "PERPETUAL",
    include_patterns_smc: bool = True,
) -> dict[str, Any]:
    """Produce a standardized causal snapshot for one timeframe."""
    tf = timeframe.upper()
    if len(candles) < 35:
        return {
            "timeframe": tf,
            "status": "INSUFFICIENT_HISTORY",
            "candle_count": len(candles),
            "trend_state": "DATA_UNAVAILABLE",
            "trend_score": 0.0,
            "regime": "UNCERTAIN",
            "close_ts_utc": candles[-1]["timestamp_utc"] if candles else None,
        }

    opens = np.array([float(c["open"]) for c in candles], dtype=np.float64)
    highs = np.array([float(c["high"]) for c in candles], dtype=np.float64)
    lows = np.array([float(c["low"]) for c in candles], dtype=np.float64)
    closes = np.array([float(c["close"]) for c in candles], dtype=np.float64)
    vols = np.array([float(c["volume"]) for c in candles], dtype=np.float64)
    ts = [str(c["timestamp_utc"]) for c in candles]

    ema21 = _ema(closes, 21)
    ema50 = _ema(closes, 50)
    atr = _atr_array(highs, lows, closes, 14)
    c_last = float(closes[-1])
    e21 = float(ema21[-1])
    e50 = float(ema50[-1])
    e21_prev = float(ema21[-6]) if len(ema21) >= 6 else e21
    atr_last = float(atr[-1]) if np.isfinite(atr[-1]) else max(c_last * 0.005, 1e-12)

    sep_pct = (e21 - e50) / max(c_last, 1e-12) * 100.0
    slope_pct = (e21 - e21_prev) / max(abs(e21_prev), 1e-12) * 100.0
    atr_pct = (atr_last / max(c_last, 1e-12)) * 100.0

    # Composite causal trend score in [-1, +1]
    score = 0.0
    score += 0.40 if c_last > e21 else -0.40
    score += 0.35 if e21 > e50 else -0.35
    score += 0.25 if slope_pct > 0.05 else (-0.25 if slope_pct < -0.05 else 0.0)
    score = round(max(-1.0, min(1.0, score)), 3)

    if score >= 0.75:
        trend = "STRONG_BULLISH"
    elif score >= 0.35:
        trend = "BULLISH"
    elif score <= -0.75:
        trend = "STRONG_BEARISH"
    elif score <= -0.35:
        trend = "BEARISH"
    else:
        trend = "NEUTRAL"

    # Compact causal regime label
    if abs(sep_pct) >= 0.6 and abs(score) >= 0.65:
        regime = "TRENDING_UP" if score > 0 else "TRENDING_DOWN"
    elif atr_pct < 0.35:
        regime = "VOLATILITY_COMPRESSION"
    elif atr_pct > 2.2:
        regime = "VOLATILITY_EXPANSION"
    else:
        regime = "RANGING"

    pat_summary: dict[str, Any] = {}
    smc_summary: dict[str, Any] = {}
    if include_patterns_smc:
        pat = detect_causal_patterns(
            symbol=symbol, timeframe=tf,
            opens=opens, highs=highs, lows=lows, closes=closes, volumes=vols, timestamps=ts,
            provider=provider, market_type=market_type, use_talib=False,  # fast geometry/structure in MTF
        )
        smc = analyze_smc(
            symbol=symbol, timeframe=tf,
            opens=opens, highs=highs, lows=lows, closes=closes, volumes=vols, timestamps=ts,
            provider=provider, market_type=market_type,
        )
        pat_summary = {
            "consensus": pat.get("consensus_direction"),
            "confirmed_count": pat.get("confirmed_count", 0),
            "structure_tag": pat.get("structure", {}).get("structure_tag"),
        }
        smc_summary = {
            "bias": smc.get("structure", {}).get("bias"),
            "dealing_range_zone": smc.get("dealing_range", {}).get("zone"),
            "active_fvgs": len(smc.get("fvgs", {}).get("active_open", [])),
            "active_obs": len(smc.get("order_blocks", {}).get("active_order_blocks", [])),
            "mss": smc.get("mss") is not None,
        }

    return {
        "timeframe": tf,
        "status": "OK",
        "candle_count": len(candles),
        "close_ts_utc": ts[-1],
        "close_price": round(c_last, 8),
        "trend_state": trend,
        "trend_score": score,
        "ema_sep_pct": round(sep_pct, 4),
        "ema_slope_pct": round(slope_pct, 4),
        "atr_pct": round(atr_pct, 4),
        "regime": regime,
        "patterns": pat_summary,
        "smc": smc_summary,
    }


def analyze_top_down_mtf(
    *,
    symbol: str,
    candles_by_tf: dict[str, list[dict[str, Any]]],
    decision_ts_ms: int,
    style: str = "INTRADAY",
    provider: str = "binance_futures_public",
    market_type: str = "PERPETUAL",
) -> dict[str, Any]:
    """Run strictly synchronized top-down MTF intelligence across available timeframes."""
    weights = STYLE_WEIGHTS.get(style.upper(), STYLE_WEIGHTS["INTRADAY"])
    snapshots: dict[str, dict[str, Any]] = {}
    avail_weight = 0.0
    weighted_sum = 0.0
    bull_w = bear_w = 0.0

    for tf, raw_bars in candles_by_tf.items():
        tf_u = tf.upper()
        synced = as_of_sync_candles(raw_bars, decision_ts_ms)
        snap = analyze_single_timeframe_snapshot(
            symbol=symbol, timeframe=tf_u, candles=synced,
            provider=provider, market_type=market_type,
        )
        snapshots[tf_u] = snap
        w = weights.get(tf_u, 0.0)
        if snap["status"] == "OK" and w > 0:
            avail_weight += w
            s_val = float(snap["trend_score"])
            weighted_sum += w * s_val
            if s_val > 0:
                bull_w += w
            elif s_val < 0:
                bear_w += w

    norm_score = (weighted_sum / avail_weight) if avail_weight > 0 else 0.0
    long_align = round((bull_w / avail_weight) * 100.0, 1) if avail_weight > 0 else 0.0
    short_align = round((bear_w / avail_weight) * 100.0, 1) if avail_weight > 0 else 0.0
    conflict_score = round(min(long_align, short_align), 1)
    completeness = round(avail_weight * 100.0, 1)

    htf_scores = [snapshots[t]["trend_score"] for t in ("D1", "H4") if t in snapshots and snapshots[t]["status"] == "OK"]
    ltf_scores = [snapshots[t]["trend_score"] for t in ("M15", "H1") if t in snapshots and snapshots[t]["status"] == "OK"]
    htf_mean = float(np.mean(htf_scores)) if htf_scores else 0.0
    ltf_mean = float(np.mean(ltf_scores)) if ltf_scores else 0.0

    why: list[str] = []
    why_not: list[str] = []
    if avail_weight < 0.30:
        alignment = "UNCERTAIN_ALIGNMENT"
        direction = "WAIT"
        qual = "DATA_UNAVAILABLE"
        why_not.append("Insufficient synchronized timeframe weight.")
    elif htf_mean >= 0.35 and ltf_mean >= 0.35:
        alignment = "STRONG_ALIGNMENT"
        direction = "LONG"
        qual = "RESEARCH_ONLY"
        why.append(f"HTF bullish ({htf_mean:+.2f}) aligned with LTF bullish ({ltf_mean:+.2f}).")
    elif htf_mean <= -0.35 and ltf_mean <= -0.35:
        alignment = "STRONG_ALIGNMENT"
        direction = "SHORT"
        qual = "RESEARCH_ONLY"
        why.append(f"HTF bearish ({htf_mean:+.2f}) aligned with LTF bearish ({ltf_mean:+.2f}).")
    elif htf_mean >= 0.35 and ltf_mean <= -0.25:
        alignment = "PULLBACK_ALIGNMENT"
        direction = "WAIT"
        qual = "CONFIRMATION_REQUIRED"
        why.append(f"HTF bullish ({htf_mean:+.2f}) with LTF pullback ({ltf_mean:+.2f}); wait for bullish reclaim.")
        why_not.append("Do not instantly SHORT against bullish D1/H4 context.")
    elif htf_mean <= -0.35 and ltf_mean >= 0.25:
        alignment = "PULLBACK_ALIGNMENT"
        direction = "WAIT"
        qual = "CONFIRMATION_REQUIRED"
        why.append(f"HTF bearish ({htf_mean:+.2f}) with LTF bounce ({ltf_mean:+.2f}); wait for bearish rejection.")
        why_not.append("Do not instantly LONG against bearish D1/H4 context.")
    elif conflict_score >= 30.0:
        alignment = "CONFLICTING_ALIGNMENT"
        direction = "WAIT"
        qual = "CONFLICTING_EVIDENCE"
        why_not.append(f"High cross-timeframe conflict score ({conflict_score}%).")
    else:
        alignment = "PARTIAL_ALIGNMENT" if abs(norm_score) >= 0.25 else "UNCERTAIN_ALIGNMENT"
        direction = "LONG" if norm_score >= 0.45 else ("SHORT" if norm_score <= -0.45 else "WAIT")
        qual = "RESEARCH_ONLY" if direction != "WAIT" else "CONFIRMATION_REQUIRED"

    snap_id = f"mtf-{hashlib.sha256(f'{symbol}|{decision_ts_ms}|{style}'.encode()).hexdigest()[:12]}"
    return {
        "snapshot_id": snap_id,
        "engine_version": MTF_ENGINE_VERSION,
        "symbol": symbol.upper(),
        "provider": provider,
        "market_type": market_type,
        "style": style.upper(),
        "decision_ts_ms": int(decision_ts_ms),
        "analytical_direction": direction,
        "qualification_status": qual,
        "alignment_state": alignment,
        "weighted_trend_score": round(norm_score, 3),
        "long_alignment_score": long_align,
        "short_alignment_score": short_align,
        "conflict_score": conflict_score,
        "data_completeness_score": completeness,
        "is_win_probability": False,
        "execution_allowed": False,
        "why_direction": why,
        "why_not_opposite": why_not,
        "timeframes": snapshots,
    }

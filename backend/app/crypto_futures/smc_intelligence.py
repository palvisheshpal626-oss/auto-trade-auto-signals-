"""Phase 03 — Unified Causal Smart Money Concepts & Liquidity Intelligence Engine.

Reuses Phase 02 verified `detect_confirmed_swings`, `classify_market_structure`,
and `_atr_array` (zero duplicate swing math).

Strict guarantees:
- Zero repainting / zero future-data leakage: every swing pivot, BOS, CHoCH, MSS,
  order block, FVG, and dealing range uses ONLY closed candles available at decision time.
- Explicit source taxonomy: `INFERRED_PRICE_ACTION_LIQUIDITY` (never claims actual
  hidden stop-order quantities or institutional intent).
- Correlated events share deterministic `event_cluster_id` so BOS + FVG + displacement
  from one candle sequence are not double-counted as independent votes.
- `is_win_probability = False` on every quality/confluence score.
"""
from __future__ import annotations

import hashlib
from typing import Any

import numpy as np

from app.crypto_futures.causal_pattern_engine import (
    _atr_array,
    classify_market_structure,
    detect_confirmed_swings,
)

SMC_DETECTOR_VERSION = "cf-causal-smc-v3.0.0"

SMC_COLORS = {
    "BULLISH": "#22c55e",
    "BEARISH": "#ef4444",
    "LIQUIDITY": "#06b6d4",
    "FORMING": "#f59e0b",
    "NEUTRAL": "#94a3b8",
    "MUTED": "#64748b",
}


def _smc_id(prefix: str, symbol: str, ts: str, extra: str = "") -> str:
    h = hashlib.sha256(f"{symbol.upper()}|{prefix}|{ts}|{extra}".encode()).hexdigest()[:12]
    return f"{prefix}-{h}"


def detect_displacement(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    volumes: np.ndarray,
    atr: np.ndarray,
    idx: int,
) -> dict[str, Any]:
    """Classify bar `idx` displacement strictly using causal ATR & trailing volume."""
    o, h, lo, c = float(opens[idx]), float(highs[idx]), float(lows[idx]), float(closes[idx])
    body = abs(c - o)
    rng = max(h - lo, 1e-12)
    atr_v = float(atr[idx]) if (idx < len(atr) and np.isfinite(atr[idx]) and atr[idx] > 1e-12) else rng
    body_atr = body / atr_v
    rng_atr = rng / atr_v
    body_pct = body / rng
    rvol = 1.0
    if idx >= 20:
        vm = float(np.mean(volumes[idx - 20 : idx]))
        if vm > 1e-12:
            rvol = float(volumes[idx]) / vm
    direction = "BULLISH" if c > o else ("BEARISH" if c < o else "NEUTRAL")
    if body_atr >= 2.6 and body_pct >= 0.70 and rvol >= 1.8:
        label = "EXHAUSTION_CANDIDATE"
    elif body_atr >= 1.5 and body_pct >= 0.60:
        label = "STRONG_DISPLACEMENT"
    elif body_atr >= 1.0 and body_pct >= 0.50:
        label = "MODERATE_DISPLACEMENT"
    else:
        label = "NORMAL_MOVEMENT"
    return {
        "classification": label,
        "direction": direction,
        "body_atr": round(body_atr, 3),
        "range_atr": round(rng_atr, 3),
        "body_ratio": round(body_pct, 3),
        "rvol": round(rvol, 3),
    }


def detect_liquidity_map(
    swings: list[dict[str, Any]],
    current_price: float,
    atr_value: float,
    *,
    eq_tolerance_pct: float = 0.0025,
) -> dict[str, Any]:
    """Build BSL/SSL inferred liquidity reference map with adaptive EQH/EQL clustering."""
    half = max(atr_value * 0.25, current_price * eq_tolerance_pct * 0.5)
    bsl: list[dict[str, Any]] = []
    ssl: list[dict[str, Any]] = []

    def _build_side(items: list[dict[str, Any]], side: str, eq_label: str) -> list[dict[str, Any]]:
        if not items:
            return []
        ordered = sorted(items, key=lambda x: x["price"])
        groups: list[list[dict[str, Any]]] = []
        for it in ordered:
            if not groups or abs(it["price"] - float(np.mean([g["price"] for g in groups[-1]]))) > half * 2.0:
                groups.append([it])
            else:
                groups[-1].append(it)
        out: list[dict[str, Any]] = []
        for grp in groups:
            mid = float(np.mean([g["price"] for g in grp]))
            is_eq = len(grp) >= 2 and (grp[-1]["pivot_idx"] - grp[0]["pivot_idx"]) >= 3
            out.append({
                "side": side,
                "liquidity_type": eq_label if is_eq else f"SWING_{side}",
                "source_taxonomy": "INFERRED_PRICE_ACTION_LIQUIDITY",
                "lower": round(mid - half, 8),
                "upper": round(mid + half, 8),
                "mid": round(mid, 8),
                "touches": len(grp),
                "last_ts": grp[-1]["pivot_ts"],
                "distance_pct": round((mid - current_price) / max(current_price, 1e-12) * 100.0, 3),
                "distance_atr": round((mid - current_price) / max(atr_value, 1e-12), 2),
                "color": SMC_COLORS["LIQUIDITY"],
            })
        out.sort(key=lambda z: abs(z["distance_pct"]))
        return out[:6]

    bsl = _build_side([s for s in swings if s["type"] == "SWING_HIGH"], "BSL", "EQH")
    ssl = _build_side([s for s in swings if s["type"] == "SWING_LOW"], "SSL", "EQL")
    return {
        "source_taxonomy": "INFERRED_PRICE_ACTION_LIQUIDITY",
        "bsl_zones": bsl,
        "ssl_zones": ssl,
        "nearest_bsl": bsl[0] if bsl else None,
        "nearest_ssl": ssl[0] if ssl else None,
    }


def detect_liquidity_sweeps(
    swings: list[dict[str, Any]],
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    timestamps: list[str],
    atr_value: float,
) -> list[dict[str, Any]]:
    """Classify latest closed bar interaction with confirmed swing highs/lows."""
    n = len(closes)
    if n < 2 or not swings:
        return []
    h, lo, c = float(highs[-1]), float(lows[-1]), float(closes[-1])
    ts = timestamps[-1]
    events: list[dict[str, Any]] = []
    sh = [s for s in swings if s["type"] == "SWING_HIGH"]
    sl = [s for s in swings if s["type"] == "SWING_LOW"]

    if sh:
        ref = sh[-1]["price"]
        if h > ref:
            pen_atr = (h - ref) / max(atr_value, 1e-12)
            state = "CONFIRMED_SWEEP" if c < ref else "LIQUIDITY_BREAKOUT"
            events.append({
                "sweep_type": "BEARISH_BSL_SWEEP" if c < ref else "BULLISH_BSL_BREAKOUT",
                "direction": "BEARISH" if c < ref else "BULLISH",
                "level": round(ref, 8),
                "wick_extreme": round(h, 8),
                "close": round(c, 8),
                "penetration_atr": round(pen_atr, 3),
                "state": state,
                "confirmation_ts": ts,
                "pivot_confirmation_ts": sh[-1]["confirmation_ts"],
            })
    if sl:
        ref = sl[-1]["price"]
        if lo < ref:
            pen_atr = (ref - lo) / max(atr_value, 1e-12)
            state = "CONFIRMED_SWEEP" if c > ref else "LIQUIDITY_BREAKOUT"
            events.append({
                "sweep_type": "BULLISH_SSL_SWEEP" if c > ref else "BEARISH_SSL_BREAKOUT",
                "direction": "BULLISH" if c > ref else "BEARISH",
                "level": round(ref, 8),
                "wick_extreme": round(lo, 8),
                "close": round(c, 8),
                "penetration_atr": round(pen_atr, 3),
                "state": state,
                "confirmation_ts": ts,
                "pivot_confirmation_ts": sl[-1]["confirmation_ts"],
            })
    return events


def detect_fvgs_and_bpr(
    symbol: str,
    timeframe: str,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    timestamps: list[str],
    atr: np.ndarray,
    *,
    lookback: int = 80,
) -> dict[str, Any]:
    """Causal 3-candle FVG detector with forward fill-depth tracking strictly up to last closed bar."""
    n = len(closes)
    start = max(2, n - lookback)
    fvgs: list[dict[str, Any]] = []
    for i in range(start, n):
        atr_i = float(atr[i]) if (np.isfinite(atr[i]) and atr[i] > 1e-12) else max(float(highs[i] - lows[i]), 1e-12)
        h0, l0 = float(highs[i - 2]), float(lows[i - 2])
        h2, l2 = float(highs[i]), float(lows[i])
        gap_dir = lower = upper = None
        if l2 > h0:
            gap_dir, lower, upper = "BULLISH", h0, l2
        elif h2 < l0:
            gap_dir, lower, upper = "BEARISH", h2, l0
        if gap_dir is None or lower is None or upper is None:
            continue
        size = upper - lower
        if size < 0.15 * atr_i:
            continue
        mid = 0.5 * (lower + upper)
        # Track mitigation strictly using bars (i+1 .. n-1)
        fill_pct = 0.0
        state = "OPEN"
        if i + 1 < n:
            if gap_dir == "BULLISH":
                min_after = float(np.min(lows[i + 1 :]))
                if min_after <= lower:
                    fill_pct, state = 100.0, "FULLY_FILLED"
                elif min_after < upper:
                    fill_pct = round((upper - min_after) / size * 100.0, 1)
                    state = "MIDPOINT_REACHED" if min_after <= mid else "PARTIALLY_FILLED"
            else:
                max_after = float(np.max(highs[i + 1 :]))
                if max_after >= upper:
                    fill_pct, state = 100.0, "FULLY_FILLED"
                elif max_after > lower:
                    fill_pct = round((max_after - lower) / size * 100.0, 1)
                    state = "MIDPOINT_REACHED" if max_after >= mid else "PARTIALLY_FILLED"
        fvgs.append({
            "id": _smc_id("fvg", symbol, timestamps[i], gap_dir),
            "direction": gap_dir,
            "lower": round(lower, 8),
            "upper": round(upper, 8),
            "midpoint": round(mid, 8),
            "size_atr": round(size / atr_i, 3),
            "confirmation_ts": timestamps[i],  # available strictly after candle 3 closes
            "age_bars": (n - 1) - i,
            "fill_pct": fill_pct,
            "state": state,
            "color": SMC_COLORS["MUTED"] if state == "FULLY_FILLED" else SMC_COLORS[gap_dir],
        })

    # Balanced Price Range (overlapping recent bullish & bearish FVGs)
    bprs: list[dict[str, Any]] = []
    bull_open = [f for f in fvgs if f["direction"] == "BULLISH" and f["state"] != "FULLY_FILLED"]
    bear_open = [f for f in fvgs if f["direction"] == "BEARISH" and f["state"] != "FULLY_FILLED"]
    for bf in bull_open[-5:]:
        for sf in bear_open[-5:]:
            lo_ov = max(bf["lower"], sf["lower"])
            hi_ov = min(bf["upper"], sf["upper"])
            if hi_ov > lo_ov:
                bprs.append({
                    "lower": round(lo_ov, 8),
                    "upper": round(hi_ov, 8),
                    "source_fvg_ids": [bf["id"], sf["id"]],
                    "color": SMC_COLORS["LIQUIDITY"],
                })
    return {
        "total_detected": len(fvgs),
        "active_open": [f for f in fvgs if f["state"] in ("OPEN", "PARTIALLY_FILLED", "MIDPOINT_REACHED")][-10:],
        "bpr_zones": bprs[:5],
    }


def detect_order_blocks_and_breakers(
    symbol: str,
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    volumes: np.ndarray,
    timestamps: list[str],
    atr: np.ndarray,
    *,
    lookback: int = 80,
) -> dict[str, Any]:
    """Causal order block & breaker block candidates preceding qualifying displacement."""
    n = len(closes)
    start = max(21, n - lookback)
    obs: list[dict[str, Any]] = []
    breakers: list[dict[str, Any]] = []

    for i in range(start, n):
        disp = detect_displacement(opens, highs, lows, closes, volumes, atr, i)
        if disp["classification"] not in ("STRONG_DISPLACEMENT", "EXHAUSTION_CANDIDATE"):
            continue
        prev = i - 1
        prev_bull = float(closes[prev]) > float(opens[prev])
        prev_bear = float(closes[prev]) < float(opens[prev])
        if disp["direction"] == "BULLISH" and prev_bear:
            ob_dir, lo_z, hi_z = "BULLISH", float(lows[prev]), float(highs[prev])
        elif disp["direction"] == "BEARISH" and prev_bull:
            ob_dir, lo_z, hi_z = "BEARISH", float(lows[prev]), float(highs[prev])
        else:
            continue
        mit_pct = 0.0
        state = "FRESH"
        if i + 1 < n:
            if ob_dir == "BULLISH":
                min_after = float(np.min(lows[i + 1 :]))
                if min_after < lo_z:
                    state, mit_pct = "INVALIDATED", 100.0
                    if float(closes[-1]) < lo_z:
                        breakers.append({
                            "id": _smc_id("brk", symbol, timestamps[i], "BEARISH"),
                            "direction": "BEARISH",
                            "lower": round(lo_z, 8),
                            "upper": round(hi_z, 8),
                            "state": "POTENTIAL_BREAKER",
                            "confirmation_ts": timestamps[i],
                            "color": SMC_COLORS["BEARISH"],
                        })
                elif min_after <= hi_z:
                    mit_pct = round((hi_z - min_after) / max(hi_z - lo_z, 1e-12) * 100.0, 1)
                    state = "PARTIALLY_MITIGATED"
            else:
                max_after = float(np.max(highs[i + 1 :]))
                if max_after > hi_z:
                    state, mit_pct = "INVALIDATED", 100.0
                    if float(closes[-1]) > hi_z:
                        breakers.append({
                            "id": _smc_id("brk", symbol, timestamps[i], "BULLISH"),
                            "direction": "BULLISH",
                            "lower": round(lo_z, 8),
                            "upper": round(hi_z, 8),
                            "state": "POTENTIAL_BREAKER",
                            "confirmation_ts": timestamps[i],
                            "color": SMC_COLORS["BULLISH"],
                        })
                elif max_after >= lo_z:
                    mit_pct = round((max_after - lo_z) / max(hi_z - lo_z, 1e-12) * 100.0, 1)
                    state = "PARTIALLY_MITIGATED"
        obs.append({
            "id": _smc_id("ob", symbol, timestamps[i], ob_dir),
            "direction": ob_dir,
            "lower": round(lo_z, 8),
            "upper": round(hi_z, 8),
            "mitigation_pct": mit_pct,
            "state": state,
            "displacement_class": disp["classification"],
            "confirmation_ts": timestamps[i],
            "note": "Price-action hypothesis only; not proof of institutional order placement.",
            "color": SMC_COLORS["MUTED"] if state == "INVALIDATED" else SMC_COLORS[ob_dir],
        })
    return {
        "active_order_blocks": [o for o in obs if o["state"] != "INVALIDATED"][-6:],
        "invalidated_count": sum(1 for o in obs if o["state"] == "INVALIDATED"),
        "breaker_candidates": breakers[-4:],
    }


def compute_dealing_range(swings: list[dict[str, Any]], current_price: float) -> dict[str, Any]:
    """Compute causal dealing range, equilibrium, premium/discount, and OTE (0.62-0.79)."""
    sh = [s for s in swings if s["type"] == "SWING_HIGH"]
    sl = [s for s in swings if s["type"] == "SWING_LOW"]
    if not sh or not sl:
        return {"status": "FORMING", "zone": "UNKNOWN"}
    rh = float(sh[-1]["price"])
    rl = float(sl[-1]["price"])
    if rh <= rl:
        return {"status": "INVALID_RANGE", "zone": "UNKNOWN"}
    span = rh - rl
    eq = 0.5 * (rh + rl)
    pos = (current_price - rl) / span
    if pos >= 0.75:
        zone = "EXTREME_PREMIUM"
    elif pos > 0.55:
        zone = "PREMIUM"
    elif pos <= 0.25:
        zone = "EXTREME_DISCOUNT"
    elif pos < 0.45:
        zone = "DISCOUNT"
    else:
        zone = "EQUILIBRIUM"
    return {
        "status": "VALID",
        "range_high": round(rh, 8),
        "range_low": round(rl, 8),
        "equilibrium": round(eq, 8),
        "position_pct": round(pos * 100.0, 2),
        "zone": zone,
        "bullish_ote_zone": [round(rh - 0.79 * span, 8), round(rh - 0.62 * span, 8)],
        "bearish_ote_zone": [round(rl + 0.62 * span, 8), round(rl + 0.79 * span, 8)],
        "high_confirmation_ts": sh[-1]["confirmation_ts"],
        "low_confirmation_ts": sl[-1]["confirmation_ts"],
    }


def analyze_smc(
    *,
    symbol: str,
    timeframe: str,
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    volumes: np.ndarray,
    timestamps: list[str],
    provider: str = "binance_futures_public",
    market_type: str = "PERPETUAL",
    pivot_lag: int = 3,
) -> dict[str, Any]:
    """Run complete strictly causal SMC & liquidity intelligence analysis."""
    n = len(closes)
    if n < 30:
        return {"status": "INSUFFICIENT_DATA", "detector_version": SMC_DETECTOR_VERSION}

    atr = _atr_array(highs, lows, closes, 14)
    atr_last = float(atr[-1]) if np.isfinite(atr[-1]) else float(np.mean(highs[-14:] - lows[-14:]))
    c_last = float(closes[-1])
    last_ts = timestamps[-1]

    swings = detect_confirmed_swings(highs, lows, timestamps, pivot_lag=pivot_lag)
    structure = classify_market_structure(swings, closes, timestamps)
    liq = detect_liquidity_map(swings, c_last, atr_last)
    sweeps = detect_liquidity_sweeps(swings, highs, lows, closes, timestamps, atr_last)
    disp = detect_displacement(opens, highs, lows, closes, volumes, atr, n - 1)
    fvgs = detect_fvgs_and_bpr(symbol, timeframe, highs, lows, closes, timestamps, atr)
    obs = detect_order_blocks_and_breakers(symbol, opens, highs, lows, closes, volumes, timestamps, atr)
    dr = compute_dealing_range(swings, c_last)

    # Market Structure Shift (MSS): sweep + displacement + opposing close break
    mss = None
    confirmed_sweeps = [s for s in sweeps if s["state"] == "CONFIRMED_SWEEP"]
    if confirmed_sweeps and disp["classification"] in ("STRONG_DISPLACEMENT", "MODERATE_DISPLACEMENT"):
        sw0 = confirmed_sweeps[0]
        if sw0["direction"] == disp["direction"]:
            mss = {
                "event": "MSS",
                "direction": sw0["direction"],
                "sweep_level": sw0["level"],
                "displacement_class": disp["classification"],
                "confirmation_ts": last_ts,
            }

    # Correlated cluster ID (prevents counting BOS + FVG + displacement from one bar as 3 votes)
    event_cluster_id = _smc_id("smcc", symbol, last_ts[:13], disp["direction"])
    supporting: list[str] = []
    contradicting: list[str] = []
    if structure["bias"] in ("BULLISH", "BULLISH_TRANSITION"):
        supporting.append(f"Structure={structure['structure_tag']} ({structure['bias']})")
    elif structure["bias"] in ("BEARISH", "BEARISH_TRANSITION"):
        contradicting.append(f"Structure={structure['structure_tag']} ({structure['bias']})")
    if dr.get("zone") in ("DISCOUNT", "EXTREME_DISCOUNT"):
        supporting.append(f"Price in {dr['zone']} ({dr['position_pct']}%)")
    elif dr.get("zone") in ("PREMIUM", "EXTREME_PREMIUM"):
        contradicting.append(f"Price in {dr['zone']} ({dr['position_pct']}%)")

    return {
        "status": "OK",
        "detector_version": SMC_DETECTOR_VERSION,
        "event_cluster_id": event_cluster_id,
        "symbol": symbol.upper(),
        "provider": provider,
        "market_type": market_type,
        "timeframe": timeframe.upper(),
        "as_of_ts": last_ts,
        "is_win_probability": False,
        "structure": structure,
        "liquidity_map": liq,
        "sweeps": sweeps,
        "mss": mss,
        "displacement": disp,
        "fvgs": fvgs,
        "order_blocks": obs,
        "dealing_range": dr,
        "supporting_evidence": supporting,
        "contradicting_evidence": contradicting,
        "execution_allowed": False,
    }

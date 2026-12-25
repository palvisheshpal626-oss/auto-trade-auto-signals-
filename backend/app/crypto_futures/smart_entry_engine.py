"""Phase 09 — Smart Entry Timing, Retest Confirmation & False Breakout Prevention Engine.

Reuses verified components from Phases 01–08:
- `causal_pattern_engine._atr_array`
- `mtf_intelligence._ema`

Strict causal & safety guarantees:
- Structural boundaries use strictly past closed bars (`[-lookback-1:-1]`).
- Separates pre-entry trap risk (`BULL_TRAP_RISK` / `BEAR_TRAP_RISK`) from observed
  post-breakout failure (`BULL_TRAP_CONFIRMED` / `BEAR_TRAP_CONFIRMED`). Never leaks
  future failure retroactively.
- Conservative limit-fill model requires price penetration beyond limit (not mere wick touch).
- Preserves `min_reward_risk = 1.80`, `is_win_probability = False`, `execution_allowed = False`.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from app.crypto_futures.causal_pattern_engine import _atr_array
from app.crypto_futures.mtf_intelligence import _ema

SMART_ENTRY_VERSION = "cf-smart-entry-v9.0.0"
MIN_REWARD_RISK = 1.80

ENTRY_STRATEGY_REGISTRY: list[dict[str, Any]] = [
    {"id": f"SE-{i:02d}", "name": name, "version": "9.0.0", "execution_permission": "SHADOW_ONLY", "validation_status": "RESEARCH_ONLY"}
    for i, name in enumerate([
        "BREAKOUT_CONFIRMATION", "BREAKOUT_RETEST", "BREAKDOWN_RETEST", "TREND_PULLBACK",
        "LIQUIDITY_SWEEP_REVERSAL", "ORDER_BLOCK_ENTRY", "FAIR_VALUE_GAP_ENTRY",
        "SUPPORT_REJECTION", "RESISTANCE_REJECTION", "MOMENTUM_CONTINUATION",
        "RANGE_REVERSAL", "COMPRESSION_BREAKOUT", "MTF_CONFIRMATION",
        "ORDER_FLOW_CONFIRMATION", "FAILED_BREAKOUT_REVERSAL", "ADAPTIVE_LIMIT_ENTRY",
    ], start=1)
]

ENTRY_LIFECYCLE_STATES: tuple[str, ...] = (
    "DISCOVERED", "SETUP_FORMING", "SETUP_CONFIRMED", "WAITING_FOR_BREAKOUT",
    "WAITING_FOR_RETEST", "WAITING_FOR_PULLBACK", "WAITING_FOR_CONFIRMATION",
    "ENTRY_ZONE_REACHED", "ENTRY_TRIGGERED", "SHADOW_FILLED", "SHADOW_PARTIALLY_FILLED",
    "SHADOW_POSITION_ACTIVE", "ENTRY_INVALIDATED", "ENTRY_EXPIRED",
    "ENTRY_NOT_TRIGGERED", "REJECTED", "OUTCOME_RESOLVED",
)


def evaluate_breakout_context(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    vols: np.ndarray,
    *,
    lookback: int = 20,
    min_displacement_atr: float = 0.15,
    min_body_ratio: float = 0.50,
    min_rel_vol: float = 1.15,
) -> dict[str, Any]:
    """Causal breakout/breakdown assessment using strictly prior boundary."""
    n = len(closes)
    if n < lookback + 15:
        return {"state": "INSUFFICIENT_HISTORY", "direction": "WAIT", "strength_score": 0.0}

    atr_arr = _atr_array(highs, lows, closes, 14)
    atr_i = float(atr_arr[-1]) if np.isfinite(atr_arr[-1]) else 0.0
    if atr_i <= 1e-12:
        return {"state": "INVALID_ATR", "direction": "WAIT", "strength_score": 0.0}

    res_lvl = float(np.max(highs[-lookback - 1 : -1]))
    sup_lvl = float(np.min(lows[-lookback - 1 : -1]))
    o_i, h_i, l_i, c_i = float(opens[-1]), float(highs[-1]), float(lows[-1]), float(closes[-1])
    rng = max(h_i - l_i, 1e-12)
    body_ratio = abs(c_i - o_i) / rng
    clv = (c_i - l_i) / rng  # 1.0 = closed at high, 0.0 = closed at low
    upper_wick = (h_i - max(o_i, c_i)) / rng
    lower_wick = (min(o_i, c_i) - l_i) / rng
    v_mean = float(np.mean(vols[-lookback - 1 : -1]))
    rel_vol = float(vols[-1] / max(v_mean, 1e-12)) if v_mean > 0 else 1.0

    # Bullish breakout attempt/confirmation
    if h_i > res_lvl:
        disp_atr = (c_i - res_lvl) / atr_i
        if c_i <= res_lvl:
            return {
                "state": "BULL_SWEEP_OR_REJECTION",
                "direction": "LONG",
                "boundary": round(res_lvl, 8),
                "displacement_atr": round(disp_atr, 3),
                "body_ratio": round(body_ratio, 3),
                "clv": round(clv, 3),
                "opposing_wick_ratio": round(upper_wick, 3),
                "rel_vol": round(rel_vol, 3),
                "strength_score": round(max(0.0, min(40.0, clv * 40.0)), 1),
                "is_win_probability": False,
            }
        strong = disp_atr >= min_displacement_atr and body_ratio >= min_body_ratio and rel_vol >= min_rel_vol and upper_wick <= 0.35
        score = min(100.0, (min(disp_atr, 1.0) * 35.0) + (body_ratio * 25.0) + (min(rel_vol, 2.0) / 2.0 * 25.0) + (clv * 15.0))
        return {
            "state": "CONFIRMED_BREAKOUT" if strong else "WEAK_BREAKOUT_RISK",
            "direction": "LONG",
            "boundary": round(res_lvl, 8),
            "displacement_atr": round(disp_atr, 3),
            "body_ratio": round(body_ratio, 3),
            "clv": round(clv, 3),
            "opposing_wick_ratio": round(upper_wick, 3),
            "rel_vol": round(rel_vol, 3),
            "strength_score": round(score, 1),
            "is_win_probability": False,
        }

    # Bearish breakdown attempt/confirmation
    if l_i < sup_lvl:
        disp_atr = (sup_lvl - c_i) / atr_i
        if c_i >= sup_lvl:
            return {
                "state": "BEAR_SWEEP_OR_REJECTION",
                "direction": "SHORT",
                "boundary": round(sup_lvl, 8),
                "displacement_atr": round(disp_atr, 3),
                "body_ratio": round(body_ratio, 3),
                "clv": round(clv, 3),
                "opposing_wick_ratio": round(lower_wick, 3),
                "rel_vol": round(rel_vol, 3),
                "strength_score": round(max(0.0, min(40.0, (1.0 - clv) * 40.0)), 1),
                "is_win_probability": False,
            }
        strong = disp_atr >= min_displacement_atr and body_ratio >= min_body_ratio and rel_vol >= min_rel_vol and lower_wick <= 0.35
        score = min(100.0, (min(disp_atr, 1.0) * 35.0) + (body_ratio * 25.0) + (min(rel_vol, 2.0) / 2.0 * 25.0) + ((1.0 - clv) * 15.0))
        return {
            "state": "CONFIRMED_BREAKDOWN" if strong else "WEAK_BREAKDOWN_RISK",
            "direction": "SHORT",
            "boundary": round(sup_lvl, 8),
            "displacement_atr": round(disp_atr, 3),
            "body_ratio": round(body_ratio, 3),
            "clv": round(clv, 3),
            "opposing_wick_ratio": round(lower_wick, 3),
            "rel_vol": round(rel_vol, 3),
            "strength_score": round(score, 1),
            "is_win_probability": False,
        }

    return {"state": "NO_BREAKOUT", "direction": "WAIT", "boundary": None, "strength_score": 0.0, "is_win_probability": False}


def detect_market_traps(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    *,
    lookback: int = 20,
    wick_risk_threshold: float = 0.45,
) -> dict[str, Any]:
    """Separate causal pre-entry trap RISK from observed post-breakout trap CONFIRMATION."""
    n = len(closes)
    if n < lookback + 3:
        return {"bull_trap": "NONE", "bear_trap": "NONE", "evidence": []}

    # Strictly prior boundary BEFORE bar -2
    res_prev = float(np.max(highs[-lookback - 2 : -2]))
    sup_prev = float(np.min(lows[-lookback - 2 : -2]))
    c_prev, h_prev, l_prev = float(closes[-2]), float(highs[-2]), float(lows[-2])
    c_now, h_now, l_now = float(closes[-1]), float(highs[-1]), float(lows[-1])
    rng_now = max(h_now - l_now, 1e-12)
    u_wick_now = (h_now - max(c_now, c_prev)) / rng_now
    l_wick_now = (min(c_now, c_prev) - l_now) / rng_now

    bull = "NONE"
    bear = "NONE"
    ev: list[str] = []

    if c_prev > res_prev and c_now < res_prev:
        bull = "BULL_TRAP_CONFIRMED"
        ev.append(f"Closed back below prior resistance {res_prev:.6g} after prior breakout close.")
    elif h_now > res_prev and (c_now <= res_prev or u_wick_now >= wick_risk_threshold):
        bull = "BULL_TRAP_RISK"
        ev.append(f"Upside rejection near {res_prev:.6g} (upper_wick={u_wick_now:.2f}).")

    if c_prev < sup_prev and c_now > sup_prev:
        bear = "BEAR_TRAP_CONFIRMED"
        ev.append(f"Closed back above prior support {sup_prev:.6g} after prior breakdown close.")
    elif l_now < sup_prev and (c_now >= sup_prev or l_wick_now >= wick_risk_threshold):
        bear = "BEAR_TRAP_RISK"
        ev.append(f"Downside rejection near {sup_prev:.6g} (lower_wick={l_wick_now:.2f}).")

    return {"bull_trap": bull, "bear_trap": bear, "evidence": ev}


def check_price_extension(
    closes: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    *,
    direction: str,
    max_ema_atr: float = 2.2,
) -> dict[str, Any]:
    """Anti-chase guard using ATR-normalized distance from EMA21."""
    if len(closes) < 30 or direction not in ("LONG", "SHORT"):
        return {"state": "OK", "ema_dist_atr": 0.0}
    ema21 = _ema(closes[-60:], 21)
    atr = _atr_array(highs[-40:], lows[-40:], closes[-40:], 14)
    atr_last = float(atr[-1]) if np.isfinite(atr[-1]) else 0.0
    if atr_last <= 1e-12:
        return {"state": "OK", "ema_dist_atr": 0.0}
    c_last = float(closes[-1])
    e21 = float(ema21[-1])
    dist_atr = ((c_last - e21) / atr_last) if direction == "LONG" else ((e21 - c_last) / atr_last)
    if dist_atr > max_ema_atr * 1.35:
        state = "ENTRY_TOO_LATE"
    elif dist_atr > max_ema_atr:
        state = "WAIT_FOR_PULLBACK"
    else:
        state = "OK"
    return {"state": state, "ema_dist_atr": round(dist_atr, 3), "max_ema_atr": max_ema_atr}


def evaluate_retest_state(
    *,
    direction: str,
    boundary: float,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    atr: float,
    max_tol_atr: float = 0.5,
) -> str:
    """Classify retest status causally against broken boundary."""
    if atr <= 1e-12 or len(closes) < 2:
        return "RETEST_NOT_REQUIRED"
    tol = atr * max_tol_atr
    c_now = float(closes[-1])
    if direction == "LONG":
        if c_now < boundary - tol:
            return "RETEST_FAILED"
        if float(lows[-1]) <= boundary + tol and c_now > boundary:
            return "RETEST_CONFIRMED"
        return "RETEST_PENDING"
    if direction == "SHORT":
        if c_now > boundary + tol:
            return "RETEST_FAILED"
        if float(highs[-1]) >= boundary - tol and c_now < boundary:
            return "RETEST_CONFIRMED"
        return "RETEST_PENDING"
    return "RETEST_NOT_REQUIRED"


def simulate_conservative_limit_fill(
    *,
    direction: str,
    limit_price: float,
    highs: np.ndarray,
    lows: np.ndarray,
    start_idx: int,
    validity_bars: int = 6,
    min_penetration_bps: float = 2.0,
) -> dict[str, Any]:
    """Conservative limit fill model: requires price penetration beyond limit (no mere touch)."""
    end_idx = min(len(highs), start_idx + validity_bars)
    pen = limit_price * (min_penetration_bps / 10_000.0)
    for j in range(start_idx, end_idx):
        if direction == "LONG" and float(lows[j]) <= limit_price - pen:
            return {"status": "SHADOW_FILLED", "fill_idx": j, "fill_price": limit_price, "bars_to_fill": j - start_idx + 1}
        if direction == "SHORT" and float(highs[j]) >= limit_price + pen:
            return {"status": "SHADOW_FILLED", "fill_idx": j, "fill_price": limit_price, "bars_to_fill": j - start_idx + 1}
    return {"status": "ENTRY_EXPIRED", "fill_idx": None, "fill_price": None, "bars_to_fill": None}


def evaluate_smart_entry(
    *,
    symbol: str,
    timeframe: str,
    candles: list[dict[str, Any]],
    direction: str = "AUTO",
    is_stale: bool = False,
) -> dict[str, Any]:
    """Run full causal Phase 09 smart entry & trap assessment at the latest closed bar."""
    sym = symbol.upper()
    tf = timeframe.upper()
    if is_stale or len(candles) < 40:
        return {
            "version": SMART_ENTRY_VERSION,
            "symbol": sym,
            "timeframe": tf,
            "lifecycle_state": "REJECTED",
            "reason": "STALE_DATA" if is_stale else "INSUFFICIENT_HISTORY",
            "execution_allowed": False,
            "shadow_mode": True,
            "is_win_probability": False,
        }

    opens = np.array([float(c["open"]) for c in candles], dtype=np.float64)
    highs = np.array([float(c["high"]) for c in candles], dtype=np.float64)
    lows = np.array([float(c["low"]) for c in candles], dtype=np.float64)
    closes = np.array([float(c["close"]) for c in candles], dtype=np.float64)
    vols = np.array([float(c.get("volume", 0.0)) for c in candles], dtype=np.float64)
    atr_arr = _atr_array(highs, lows, closes, 14)
    atr = float(atr_arr[-1]) if np.isfinite(atr_arr[-1]) else 0.0
    c_last = float(closes[-1])

    bo = evaluate_breakout_context(opens, highs, lows, closes, vols)
    traps = detect_market_traps(highs, lows, closes)
    eff_dir = bo["direction"] if direction == "AUTO" else direction.upper()
    ext = check_price_extension(closes, highs, lows, direction=eff_dir)

    zone_half = atr * 0.25
    preferred = c_last
    if eff_dir == "LONG":
        zone_low = round(preferred - zone_half, 8)
        zone_high = round(preferred + zone_half * 0.5, 8)
        sl = round(preferred - max(atr * 1.5, c_last * 0.0025), 8)
        tp1 = round(preferred + (preferred - sl) * 2.0, 8)
    elif eff_dir == "SHORT":
        zone_low = round(preferred - zone_half * 0.5, 8)
        zone_high = round(preferred + zone_half, 8)
        sl = round(preferred + max(atr * 1.5, c_last * 0.0025), 8)
        tp1 = round(preferred - (sl - preferred) * 2.0, 8)
    else:
        zone_low = zone_high = sl = tp1 = None

    # Determine conservative lifecycle state
    if eff_dir not in ("LONG", "SHORT"):
        lifecycle = "WAITING_FOR_BREAKOUT"
    elif (eff_dir == "LONG" and traps["bull_trap"] == "BULL_TRAP_CONFIRMED") or (eff_dir == "SHORT" and traps["bear_trap"] == "BEAR_TRAP_CONFIRMED"):
        lifecycle = "ENTRY_INVALIDATED"
    elif ext["state"] in ("WAIT_FOR_PULLBACK", "ENTRY_TOO_LATE"):
        lifecycle = "WAITING_FOR_PULLBACK"
    elif bo["state"] in ("WEAK_BREAKOUT_RISK", "WEAK_BREAKDOWN_RISK", "BULL_SWEEP_OR_REJECTION", "BEAR_SWEEP_OR_REJECTION"):
        lifecycle = "WAITING_FOR_CONFIRMATION"
    elif bo["state"] in ("CONFIRMED_BREAKOUT", "CONFIRMED_BREAKDOWN"):
        lifecycle = "SETUP_CONFIRMED"
    else:
        lifecycle = "SETUP_FORMING"

    return {
        "version": SMART_ENTRY_VERSION,
        "symbol": sym,
        "timeframe": tf,
        "direction": eff_dir,
        "lifecycle_state": lifecycle,
        "current_price": round(c_last, 8),
        "entry_zone": {"low": zone_low, "high": zone_high, "preferred": round(preferred, 8)},
        "preliminary_sl": sl,
        "preliminary_tp1": tp1,
        "reward_risk_tp1": 2.0 if sl is not None else 0.0,
        "min_reward_risk_preserved": MIN_REWARD_RISK,
        "breakout": bo,
        "traps": traps,
        "extension": ext,
        "is_win_probability": False,
        "execution_permission": "SHADOW_ONLY",
        "execution_allowed": False,
        "shadow_mode": True,
    }

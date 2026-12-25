"""Phase 02 — Unified Causal Chart Pattern Recognition & Market Structure Engine.

Strict guarantees:
- Zero repainting / zero future-data leakage: every swing pivot at index `k` is
  emitted strictly at `confirmation_index = k + pivot_lag` (never backdated).
- Prefix-invariant: running on `candles[:T+1]` produces identical decisions at
  index `T` as running on `candles[:T+50]`.
- Adaptive candle geometry handles zero-range, near-zero-body, and missing volume.
- Pattern quality score is an explainable structural metric, NEVER a win probability.
- Preserves analytical direction separately from qualification and execution locks.
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

try:
    import talib
    HAS_TALIB = True
    TALIB_CDL_FUNCTIONS: list[str] = sorted(
        fn for fn in dir(talib) if fn.startswith("CDL") and callable(getattr(talib, fn))
    )
except Exception:
    talib = None  # type: ignore[assignment]
    HAS_TALIB = False
    TALIB_CDL_FUNCTIONS = []

DETECTOR_VERSION = "cf-causal-patterns-v2.0.0"

SEMANTIC_COLORS = {
    "BULLISH": "#22c55e",   # green
    "BEARISH": "#ef4444",   # red
    "FORMING": "#f59e0b",   # amber
    "NEUTRAL": "#94a3b8",   # neutral
    "INVALIDATED": "#64748b",  # muted
}


@dataclass(slots=True)
class CausalPatternRecord:
    pattern_id: str
    event_cluster_id: str
    symbol: str
    provider: str
    market_type: str
    timeframe: str
    pattern_family: str          # CANDLESTICK | FORMATION | STRUCTURE | TRAP
    pattern_name: str
    direction: str               # BULLISH | BEARISH | NEUTRAL
    formation_start_idx: int
    formation_end_idx: int
    detection_idx: int
    confirmation_idx: int | None
    formation_start_ts: str
    formation_end_ts: str
    detection_ts: str
    confirmation_ts: str | None
    key_levels: dict[str, float]
    lifecycle_state: str         # FORMING | DETECTED | WAITING_FOR_CONFIRMATION | CONFIRMED | INVALIDATED | EXPIRED
    confirmation_conditions: list[str]
    invalidation_conditions: list[str]
    quality_score: float         # 0-100, NEVER win probability
    quality_components: dict[str, float]
    color: str
    is_win_probability: bool = False
    detector_version: str = DETECTOR_VERSION
    annotations: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_candle_geometry(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    volumes: np.ndarray | None = None,
    *,
    atr14: float | None = None,
) -> dict[str, Any]:
    """Compute adaptive candlestick geometry for the latest closed bar (safe on zero-range)."""
    o = float(opens[-1])
    h = float(highs[-1])
    lo = float(lows[-1])
    c = float(closes[-1])
    rng = max(h - lo, 0.0)
    body = abs(c - o)
    upper_wick = max(0.0, h - max(o, c))
    lower_wick = max(0.0, min(o, c) - lo)
    safe_rng = rng if rng > 1e-12 else 1e-12
    safe_body = body if body > 1e-12 else 1e-12
    atr_v = float(atr14) if (atr14 is not None and atr14 > 1e-12) else safe_rng
    rvol = 1.0
    if volumes is not None and len(volumes) >= 21:
        vm = float(np.mean(volumes[-21:-1]))
        if vm > 1e-12:
            rvol = float(volumes[-1]) / vm
    return {
        "range": round(rng, 8),
        "body": round(body, 8),
        "upper_wick": round(upper_wick, 8),
        "lower_wick": round(lower_wick, 8),
        "body_to_range": round(body / safe_rng, 4) if rng > 1e-12 else 0.0,
        "upper_wick_to_range": round(upper_wick / safe_rng, 4) if rng > 1e-12 else 0.0,
        "lower_wick_to_range": round(lower_wick / safe_rng, 4) if rng > 1e-12 else 0.0,
        "wick_to_body": round((upper_wick + lower_wick) / safe_body, 4) if body > 1e-12 else 0.0,
        "close_position": round((c - lo) / safe_rng, 4) if rng > 1e-12 else 0.5,
        "body_atr": round(body / atr_v, 4),
        "range_atr": round(rng / atr_v, 4),
        "rvol": round(rvol, 3),
        "is_bullish": c > o,
        "is_zero_range": rng <= 1e-12,
    }


def _atr_array(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(closes)
    if n < 2:
        return np.zeros(n, dtype=np.float64)
    prev_c = np.roll(closes, 1)
    prev_c[0] = closes[0]
    tr = np.maximum(highs - lows, np.maximum(np.abs(highs - prev_c), np.abs(lows - prev_c)))
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= period:
        out[period - 1] = float(np.mean(tr[:period]))
        alpha = 1.0 / period
        for i in range(period, n):
            out[i] = out[i - 1] * (1.0 - alpha) + tr[i] * alpha
    return out


def detect_confirmed_swings(
    highs: np.ndarray,
    lows: np.ndarray,
    timestamps: list[str],
    *,
    pivot_lag: int = 3,
) -> list[dict[str, Any]]:
    """Strictly causal fractal swing detector.

    A pivot at index `k` is ONLY confirmed and visible at `confirmation_idx = k + pivot_lag`.
    It is never emitted for `k > len(highs) - 1 - pivot_lag`.
    """
    n = len(highs)
    lag = max(1, int(pivot_lag))
    swings: list[dict[str, Any]] = []
    if n < 2 * lag + 1:
        return swings
    for k in range(lag, n - lag):
        conf = k + lag
        hw = highs[k - lag : k + lag + 1]
        lw = lows[k - lag : k + lag + 1]
        hv = float(highs[k])
        lv = float(lows[k])
        if hv == float(np.max(hw)) and hv > float(np.max(highs[k - lag : k])):
            swings.append({
                "type": "SWING_HIGH",
                "pivot_idx": k,
                "pivot_ts": timestamps[k],
                "confirmation_idx": conf,
                "confirmation_ts": timestamps[conf],
                "price": hv,
            })
        if lv == float(np.min(lw)) and lv < float(np.min(lows[k - lag : k])):
            swings.append({
                "type": "SWING_LOW",
                "pivot_idx": k,
                "pivot_ts": timestamps[k],
                "confirmation_idx": conf,
                "confirmation_ts": timestamps[conf],
                "price": lv,
            })
    return swings


def classify_market_structure(
    swings: list[dict[str, Any]],
    closes: np.ndarray,
    timestamps: list[str],
    *,
    eq_tolerance_pct: float = 0.0025,
) -> dict[str, Any]:
    """Derive HH/HL/LH/LL, EQH/EQL, BOS, and CHoCH strictly from confirmed swings."""
    sh = [s for s in swings if s["type"] == "SWING_HIGH"]
    sl = [s for s in swings if s["type"] == "SWING_LOW"]
    labels: list[str] = []
    if len(sh) >= 2:
        p1, p2 = sh[-2]["price"], sh[-1]["price"]
        if abs(p2 - p1) / max(p1, 1e-12) <= eq_tolerance_pct:
            labels.append("EQH")
        else:
            labels.append("HH" if p2 > p1 else "LH")
    if len(sl) >= 2:
        p1, p2 = sl[-2]["price"], sl[-1]["price"]
        if abs(p2 - p1) / max(p1, 1e-12) <= eq_tolerance_pct:
            labels.append("EQL")
        else:
            labels.append("HL" if p2 > p1 else "LL")

    bias = "RANGE"
    if "HH" in labels and "HL" in labels:
        bias = "BULLISH"
    elif "LH" in labels and "LL" in labels:
        bias = "BEARISH"
    elif "HH" in labels or "HL" in labels:
        bias = "BULLISH_TRANSITION"
    elif "LH" in labels or "LL" in labels:
        bias = "BEARISH_TRANSITION"

    # Confirmed close-based BOS / CHoCH check on the LATEST closed bar vs most recent confirmed swing
    last_close = float(closes[-1]) if len(closes) else 0.0
    last_ts = timestamps[-1] if timestamps else ""
    bos = None
    choch = None
    if sh and last_close > sh[-1]["price"]:
        ev_type = "BOS" if bias in ("BULLISH", "BULLISH_TRANSITION") else "CHOCH"
        ev = {
            "event": ev_type,
            "direction": "BULLISH",
            "broken_level": round(sh[-1]["price"], 8),
            "confirmation_ts": last_ts,
            "pivot_confirmation_ts": sh[-1]["confirmation_ts"],
        }
        if ev_type == "BOS":
            bos = ev
        else:
            choch = ev
    elif sl and last_close < sl[-1]["price"]:
        ev_type = "BOS" if bias in ("BEARISH", "BEARISH_TRANSITION") else "CHOCH"
        ev = {
            "event": ev_type,
            "direction": "BEARISH",
            "broken_level": round(sl[-1]["price"], 8),
            "confirmation_ts": last_ts,
            "pivot_confirmation_ts": sl[-1]["confirmation_ts"],
        }
        if ev_type == "BOS":
            bos = ev
        else:
            choch = ev

    return {
        "labels": labels,
        "structure_tag": "/".join(labels) if labels else "FORMING",
        "bias": bias,
        "latest_confirmed_high": sh[-1] if sh else None,
        "latest_confirmed_low": sl[-1] if sl else None,
        "bos": bos,
        "choch": choch,
        "confirmed_swing_count": len(swings),
    }


def detect_sr_zones(
    swings: list[dict[str, Any]],
    current_price: float,
    atr_value: float,
    *,
    min_touches: int = 2,
) -> dict[str, list[dict[str, Any]]]:
    """Cluster confirmed swing highs/lows into ATR-width support & resistance zones."""
    zone_half = max(atr_value * 0.35, current_price * 0.0015)

    def _cluster(items: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
        sorted_items = sorted(items, key=lambda x: x["price"])
        groups: list[list[dict[str, Any]]] = []
        for it in sorted_items:
            if not groups or abs(it["price"] - float(np.mean([g["price"] for g in groups[-1]]))) > zone_half * 2.0:
                groups.append([it])
            else:
                groups[-1].append(it)
        zones: list[dict[str, Any]] = []
        for grp in groups:
            if len(grp) < min_touches:
                continue
            mid = float(np.mean([g["price"] for g in grp]))
            zones.append({
                "kind": kind,
                "lower": round(mid - zone_half, 8),
                "upper": round(mid + zone_half, 8),
                "mid": round(mid, 8),
                "touches": len(grp),
                "last_touch_ts": grp[-1]["pivot_ts"],
                "distance_pct": round((mid - current_price) / max(current_price, 1e-12) * 100.0, 3),
            })
        zones.sort(key=lambda z: abs(z["distance_pct"]))
        return zones[:5]

    supports = _cluster([s for s in swings if s["type"] == "SWING_LOW"], "SUPPORT")
    resistances = _cluster([s for s in swings if s["type"] == "SWING_HIGH"], "RESISTANCE")
    return {"support": supports, "resistance": resistances}


def detect_causal_trendlines(swings: list[dict[str, Any]], current_idx: int) -> list[dict[str, Any]]:
    """Fit simple causal ascending support / descending resistance from last 2 confirmed swings."""
    lines: list[dict[str, Any]] = []
    sl = [s for s in swings if s["type"] == "SWING_LOW"]
    sh = [s for s in swings if s["type"] == "SWING_HIGH"]
    if len(sl) >= 2:
        a, b = sl[-2], sl[-1]
        if b["pivot_idx"] > a["pivot_idx"] and b["price"] > a["price"]:
            slope = (b["price"] - a["price"]) / (b["pivot_idx"] - a["pivot_idx"])
            proj = b["price"] + slope * (current_idx - b["pivot_idx"])
            lines.append({
                "kind": "ASCENDING_SUPPORT",
                "direction": "BULLISH",
                "anchor_1": {"idx": a["pivot_idx"], "ts": a["pivot_ts"], "price": a["price"]},
                "anchor_2": {"idx": b["pivot_idx"], "ts": b["pivot_ts"], "price": b["price"]},
                "projected_price": round(proj, 8),
                "slope_per_bar": round(slope, 8),
                "confirmed_at_ts": b["confirmation_ts"],
            })
    if len(sh) >= 2:
        a, b = sh[-2], sh[-1]
        if b["pivot_idx"] > a["pivot_idx"] and b["price"] < a["price"]:
            slope = (b["price"] - a["price"]) / (b["pivot_idx"] - a["pivot_idx"])
            proj = b["price"] + slope * (current_idx - b["pivot_idx"])
            lines.append({
                "kind": "DESCENDING_RESISTANCE",
                "direction": "BEARISH",
                "anchor_1": {"idx": a["pivot_idx"], "ts": a["pivot_ts"], "price": a["price"]},
                "anchor_2": {"idx": b["pivot_idx"], "ts": b["pivot_ts"], "price": b["price"]},
                "projected_price": round(proj, 8),
                "slope_per_bar": round(slope, 8),
                "confirmed_at_ts": b["confirmation_ts"],
            })
    return lines


def _cluster_id(symbol: str, direction: str, ts: str) -> str:
    h = hashlib.sha256(f"{symbol.upper()}|{direction.upper()}|{ts[:13]}".encode()).hexdigest()[:12]
    return f"ptc-{h}"


def _pat_id(symbol: str, name: str, ts: str) -> str:
    h = hashlib.sha256(f"{symbol.upper()}|{name}|{ts}".encode()).hexdigest()[:12]
    return f"pat-{h}"


def detect_causal_patterns(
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
    use_talib: bool = True,
) -> dict[str, Any]:
    """Run full strictly causal pattern, swing, structure, S/R, and trendline analysis."""
    n = len(closes)
    if n < 25:
        return {"status": "INSUFFICIENT_DATA", "patterns": [], "swings": [], "structure": {"bias": "UNKNOWN"}}

    atr_arr = _atr_array(highs, lows, closes, 14)
    atr_last = float(atr_arr[-1]) if np.isfinite(atr_arr[-1]) else float(np.mean(highs[-14:] - lows[-14:]))
    geom = compute_candle_geometry(opens, highs, lows, closes, volumes, atr14=atr_last)
    swings = detect_confirmed_swings(highs, lows, timestamps, pivot_lag=pivot_lag)
    structure = classify_market_structure(swings, closes, timestamps)
    sr_zones = detect_sr_zones(swings, float(closes[-1]), atr_last)
    trendlines = detect_causal_trendlines(swings, n - 1)

    patterns: list[CausalPatternRecord] = []
    last_idx = n - 1
    last_ts = timestamps[last_idx]
    c_last = float(closes[-1])
    h_last = float(highs[-1])
    lo_last = float(lows[-1])

    def _emit(
        family: str,
        name: str,
        direction: str,
        start_idx: int,
        end_idx: int,
        lifecycle: str,
        levels: dict[str, float],
        conf_conds: list[str],
        inv_conds: list[str],
        q_base: float,
    ) -> None:
        rvol_bonus = min(15.0, max(0.0, (geom["rvol"] - 1.0) * 15.0))
        struct_bonus = 10.0 if (
            (direction == "BULLISH" and "BULLISH" in structure["bias"])
            or (direction == "BEARISH" and "BEARISH" in structure["bias"])
        ) else 0.0
        q_score = round(min(100.0, q_base + rvol_bonus + struct_bonus), 1)
        color = SEMANTIC_COLORS["FORMING"] if lifecycle in ("FORMING", "WAITING_FOR_CONFIRMATION") else SEMANTIC_COLORS.get(direction, SEMANTIC_COLORS["NEUTRAL"])
        patterns.append(
            CausalPatternRecord(
                pattern_id=_pat_id(symbol, name, last_ts),
                event_cluster_id=_cluster_id(symbol, direction, last_ts),
                symbol=symbol.upper(),
                provider=provider,
                market_type=market_type,
                timeframe=timeframe.upper(),
                pattern_family=family,
                pattern_name=name,
                direction=direction,
                formation_start_idx=start_idx,
                formation_end_idx=end_idx,
                detection_idx=last_idx,
                confirmation_idx=last_idx if lifecycle == "CONFIRMED" else None,
                formation_start_ts=timestamps[start_idx],
                formation_end_ts=timestamps[end_idx],
                detection_ts=last_ts,
                confirmation_ts=last_ts if lifecycle == "CONFIRMED" else None,
                key_levels={k: round(float(v), 8) for k, v in levels.items()},
                lifecycle_state=lifecycle,
                confirmation_conditions=conf_conds,
                invalidation_conditions=inv_conds,
                quality_score=q_score,
                quality_components={"geometry_base": q_base, "rvol_bonus": round(rvol_bonus, 1), "structure_bonus": struct_bonus},
                color=color,
                annotations=[{"type": "marker", "ts": last_ts, "price": c_last, "label": name, "color": color}],
            )
        )

    # 1. TA-Lib causal candlestick registry check on latest closed bar
    if use_talib and HAS_TALIB and talib is not None:
        tail = min(n, 40)
        o_t, h_t, l_t, c_t = opens[-tail:], highs[-tail:], lows[-tail:], closes[-tail:]
        for fn_name in TALIB_CDL_FUNCTIONS:
            try:
                res = getattr(talib, fn_name)(o_t, h_t, l_t, c_t)
                val = int(res[-1])
            except Exception:
                continue
            if val == 0:
                continue
            direction = "BULLISH" if val > 0 else "BEARISH"
            clean_name = fn_name.replace("CDL", "")
            _emit(
                "CANDLESTICK",
                f"TALIB_{clean_name}",
                direction,
                max(0, last_idx - 2),
                last_idx,
                "CONFIRMED" if abs(val) >= 100 else "DETECTED",
                {"close": c_last, "high": h_last, "low": lo_last},
                ["Closed-candle TA-Lib pattern confirmed"],
                [f"Close beyond {'low' if direction == 'BULLISH' else 'high'} {lo_last if direction == 'BULLISH' else h_last:.6g}"],
                58.0,
            )

    # 2. Causal Chart Formations & Traps
    sh = [s for s in swings if s["type"] == "SWING_HIGH"]
    sl = [s for s in swings if s["type"] == "SWING_LOW"]

    # Double Top / Double Bottom (confirmed strictly by neckline close)
    if len(sh) >= 2 and sl:
        a, b = sh[-2], sh[-1]
        if abs(b["price"] - a["price"]) / max(a["price"], 1e-12) <= 0.008 and b["pivot_idx"] - a["pivot_idx"] >= 5:
            neck = min(s["price"] for s in sl if s["pivot_idx"] >= a["pivot_idx"]) if any(s["pivot_idx"] >= a["pivot_idx"] for s in sl) else sl[-1]["price"]
            life = "CONFIRMED" if c_last < neck else "WAITING_FOR_CONFIRMATION"
            _emit(
                "FORMATION", "DOUBLE_TOP", "BEARISH", a["pivot_idx"], b["pivot_idx"], life,
                {"peak_1": a["price"], "peak_2": b["price"], "neckline": neck},
                [f"Closed bar below neckline {neck:.6g}"],
                [f"Closed bar above {max(a['price'], b['price']):.6g}"],
                68.0 if life == "CONFIRMED" else 52.0,
            )

    if len(sl) >= 2 and sh:
        a, b = sl[-2], sl[-1]
        if abs(b["price"] - a["price"]) / max(a["price"], 1e-12) <= 0.008 and b["pivot_idx"] - a["pivot_idx"] >= 5:
            neck = max(s["price"] for s in sh if s["pivot_idx"] >= a["pivot_idx"]) if any(s["pivot_idx"] >= a["pivot_idx"] for s in sh) else sh[-1]["price"]
            life = "CONFIRMED" if c_last > neck else "WAITING_FOR_CONFIRMATION"
            _emit(
                "FORMATION", "DOUBLE_BOTTOM", "BULLISH", a["pivot_idx"], b["pivot_idx"], life,
                {"trough_1": a["price"], "trough_2": b["price"], "neckline": neck},
                [f"Closed bar above neckline {neck:.6g}"],
                [f"Closed bar below {min(a['price'], b['price']):.6g}"],
                68.0 if life == "CONFIRMED" else 52.0,
            )

    # Ascending / Descending / Symmetrical Triangle
    if len(sh) >= 2 and len(sl) >= 2:
        h_slope = sh[-1]["price"] - sh[-2]["price"]
        l_slope = sl[-1]["price"] - sl[-2]["price"]
        h_flat = abs(h_slope) / max(sh[-2]["price"], 1e-12) <= 0.004
        l_flat = abs(l_slope) / max(sl[-2]["price"], 1e-12) <= 0.004
        if h_flat and l_slope > 0:
            _emit("FORMATION", "ASCENDING_TRIANGLE", "BULLISH", min(sh[-2]["pivot_idx"], sl[-2]["pivot_idx"]), last_idx,
                  "CONFIRMED" if c_last > max(sh[-1]["price"], sh[-2]["price"]) else "FORMING",
                  {"resistance": sh[-1]["price"], "support_last": sl[-1]["price"]},
                  ["Close above horizontal resistance"], ["Close below ascending support"], 62.0)
        elif l_flat and h_slope < 0:
            _emit("FORMATION", "DESCENDING_TRIANGLE", "BEARISH", min(sh[-2]["pivot_idx"], sl[-2]["pivot_idx"]), last_idx,
                  "CONFIRMED" if c_last < min(sl[-1]["price"], sl[-2]["price"]) else "FORMING",
                  {"support": sl[-1]["price"], "resistance_last": sh[-1]["price"]},
                  ["Close below horizontal support"], ["Close above descending resistance"], 62.0)
        elif h_slope < 0 and l_slope > 0:
            _emit("FORMATION", "SYMMETRICAL_TRIANGLE", "NEUTRAL", min(sh[-2]["pivot_idx"], sl[-2]["pivot_idx"]), last_idx,
                  "FORMING", {"upper": sh[-1]["price"], "lower": sl[-1]["price"]},
                  ["Breakout close beyond triangle boundary"], ["Return inside apex"], 55.0)

    # Bull Flag / Bear Flag (causal impulse + tight consolidation)
    if n >= 20:
        impulse = (float(closes[-6]) - float(closes[-16])) / max(float(closes[-16]), 1e-12)
        flag_rng = (float(np.max(highs[-5:])) - float(np.min(lows[-5:]))) / max(atr_last, 1e-12)
        if impulse >= 0.025 and flag_rng <= 2.2:
            _emit("FORMATION", "BULL_FLAG", "BULLISH", n - 16, last_idx,
                  "CONFIRMED" if c_last >= float(np.max(highs[-6:-1])) else "WAITING_FOR_CONFIRMATION",
                  {"flag_high": float(np.max(highs[-5:])), "flag_low": float(np.min(lows[-5:]))},
                  ["Breakout close above flag high"], ["Close below flag low"], 64.0)
        elif impulse <= -0.025 and flag_rng <= 2.2:
            _emit("FORMATION", "BEAR_FLAG", "BEARISH", n - 16, last_idx,
                  "CONFIRMED" if c_last <= float(np.min(lows[-6:-1])) else "WAITING_FOR_CONFIRMATION",
                  {"flag_high": float(np.max(highs[-5:])), "flag_low": float(np.min(lows[-5:]))},
                  ["Breakdown close below flag low"], ["Close above flag high"], 64.0)

    # Range Breakout / Breakdown + Failed Breakout / Breakdown (Bull/Bear Trap)
    if n >= 22:
        prev_hi = float(np.max(highs[-21:-1]))
        prev_lo = float(np.min(lows[-21:-1]))
        if h_last > prev_hi and c_last < prev_hi:
            _emit("TRAP", "FAILED_BREAKOUT_BULL_TRAP", "BEARISH", n - 21, last_idx, "CONFIRMED",
                  {"swept_high": prev_hi, "wick_high": h_last, "close": c_last},
                  ["Wick pierced 20-bar high and closed back inside"], [f"Close above {h_last:.6g}"], 66.0)
        elif lo_last < prev_lo and c_last > prev_lo:
            _emit("TRAP", "FAILED_BREAKDOWN_BEAR_TRAP", "BULLISH", n - 21, last_idx, "CONFIRMED",
                  {"swept_low": prev_lo, "wick_low": lo_last, "close": c_last},
                  ["Wick pierced 20-bar low and closed back inside"], [f"Close below {lo_last:.6g}"], 66.0)
        elif c_last > prev_hi:
            _emit("FORMATION", "RANGE_BREAKOUT", "BULLISH", n - 21, last_idx, "CONFIRMED",
                  {"level": prev_hi, "close": c_last},
                  ["Closed bar above 20-bar range high"], [f"Close back below {prev_hi:.6g}"], 60.0)
        elif c_last < prev_lo:
            _emit("FORMATION", "RANGE_BREAKDOWN", "BEARISH", n - 21, last_idx, "CONFIRMED",
                  {"level": prev_lo, "close": c_last},
                  ["Closed bar below 20-bar range low"], [f"Close back above {prev_lo:.6g}"], 60.0)

    # Deduplicate by cluster & resolve overall directional bias conservatively
    bull_pts = [p for p in patterns if p.direction == "BULLISH" and p.lifecycle_state == "CONFIRMED"]
    bear_pts = [p for p in patterns if p.direction == "BEARISH" and p.lifecycle_state == "CONFIRMED"]
    if bull_pts and bear_pts:
        consensus = "WAIT_CONFLICT"
    elif bull_pts:
        consensus = "BULLISH"
    elif bear_pts:
        consensus = "BEARISH"
    else:
        consensus = "NEUTRAL"

    return {
        "status": "OK",
        "detector_version": DETECTOR_VERSION,
        "talib_available": HAS_TALIB,
        "talib_cdl_count": len(TALIB_CDL_FUNCTIONS),
        "symbol": symbol.upper(),
        "provider": provider,
        "market_type": market_type,
        "timeframe": timeframe.upper(),
        "as_of_ts": last_ts,
        "geometry": geom,
        "structure": structure,
        "sr_zones": sr_zones,
        "trendlines": trendlines,
        "consensus_direction": consensus,
        "confirmed_count": len(bull_pts) + len(bear_pts),
        "bullish_confirmed": len(bull_pts),
        "bearish_confirmed": len(bear_pts),
        "unique_clusters": len({p.event_cluster_id for p in patterns}),
        "conflict_detected": bool(bull_pts and bear_pts),
        "patterns": [p.to_dict() for p in patterns],
    }

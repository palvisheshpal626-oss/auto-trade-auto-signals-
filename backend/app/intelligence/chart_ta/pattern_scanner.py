"""Unified Automated Pattern & Price-Action Scanner (Reuses M03-M06 + Multi-Market).

Wraps existing ChartFormationEngine (14 formations) and CandlestickPatternEngine (21
patterns), adds Rounding Top/Bottom, Pennants, Cup & Handle, and Price-Action/SMC
structures with strictly zero lookahead bias and explicit stale-data downgrading.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import UTC, datetime
from typing import Any

import httpx
from loguru import logger
from pydantic import BaseModel, Field

from app.intelligence.chart_ta.candlestick_patterns import CandlestickPatternEngine
from app.intelligence.chart_ta.chart_formations import ChartFormationEngine, find_confirmed_swings
from app.market_data.models import DataValidityStatus, NormalizedCandle


class PatternDetectionRecord(BaseModel):
    pattern_id: str
    instrument: str
    market: str  # CRYPTO_SPOT | CRYPTO_FUTURES | FOREX | METALS | MT5_BROKER
    provider: str
    timeframe: str
    pattern_name: str
    pattern_category: str  # REVERSAL | CONTINUATION | CANDLESTICK | PRICE_ACTION | SMC
    direction: str  # BULLISH | BEARISH | NEUTRAL
    detection_timestamp_utc: str
    start_candle_utc: str
    end_candle_utc: str
    price_low: float
    price_high: float
    support_level: float | None = None
    resistance_level: float | None = None
    confirmation_status: str  # CONFIRMED | UNCONFIRMED | INVALIDATED
    invalidation_level: float | None = None
    strength: float = Field(ge=0.0, le=1.0)
    volume_confirmation: str = "UNAVAILABLE"  # CONFIRMED | UNCONFIRMED | UNAVAILABLE
    stale_data: bool = False
    evidence: str
    overlay_lines: list[dict[str, Any]] = Field(default_factory=list)


_REVERSAL_NAMES = {
    "HEAD_AND_SHOULDERS",
    "INVERSE_HEAD_AND_SHOULDERS",
    "DOUBLE_TOP",
    "DOUBLE_BOTTOM",
    "TRIPLE_TOP",
    "TRIPLE_BOTTOM",
    "ROUNDING_TOP",
    "ROUNDING_BOTTOM",
    "RISING_WEDGE",
    "FALLING_WEDGE",
}
_CONTINUATION_NAMES = {
    "BULLISH_FLAG",
    "BEARISH_FLAG",
    "BULL_PENNANT",
    "BEAR_PENNANT",
    "ASCENDING_TRIANGLE",
    "DESCENDING_TRIANGLE",
    "SYMMETRICAL_TRIANGLE",
    "RECTANGLE_CONSOLIDATION",
    "CUP_AND_HANDLE",
    "INVERSE_CUP_AND_HANDLE",
}
_BULLISH_FORMATIONS = {
    "INVERSE_HEAD_AND_SHOULDERS",
    "DOUBLE_BOTTOM",
    "TRIPLE_BOTTOM",
    "ROUNDING_BOTTOM",
    "FALLING_WEDGE",
    "BULLISH_FLAG",
    "BULL_PENNANT",
    "ASCENDING_TRIANGLE",
    "CUP_AND_HANDLE",
}
_BEARISH_FORMATIONS = {
    "HEAD_AND_SHOULDERS",
    "DOUBLE_TOP",
    "TRIPLE_TOP",
    "ROUNDING_TOP",
    "RISING_WEDGE",
    "BEARISH_FLAG",
    "BEAR_PENNANT",
    "DESCENDING_TRIANGLE",
    "INVERSE_CUP_AND_HANDLE",
}


def _pat_id(instrument: str, provider: str, tf: str, name: str, start_ts: str, end_ts: str) -> str:
    raw = f"{instrument}|{provider}|{tf}|{name}|{start_ts}|{end_ts}"
    return f"pat-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}"


def _volume_confirmation(candles: list[NormalizedCandle], volume_type: str) -> str:
    if not volume_type.startswith("EXCHANGE_"):
        return "UNAVAILABLE"
    vols = [float(c.real_volume or 0.0) for c in candles]
    if len(vols) < 21:
        return "UNAVAILABLE"
    avg20 = sum(vols[-21:-1]) / 20.0
    if avg20 <= 0:
        return "UNAVAILABLE"
    return "CONFIRMED" if vols[-1] >= avg20 * 1.25 else "UNCONFIRMED"


def detect_patterns_for_candles(
    candles: list[NormalizedCandle],
    *,
    instrument: str,
    market: str,
    provider: str,
    timeframe: str,
    volume_type: str = "UNAVAILABLE",
    stale_data: bool = False,
) -> list[PatternDetectionRecord]:
    """Run full zero-lookahead pattern + candlestick + price-action + SMC scan on closed bars."""
    if len(candles) < 20:
        return []
    # Guarantee chronological order & deduplication
    dedup = {c.timestamp_utc: c for c in candles}
    bars = [dedup[k] for k in sorted(dedup.keys())]
    n = len(bars)
    if n < 20:
        return []

    last = bars[-1]
    end_ts = last.timestamp_utc.isoformat()
    det_ts = datetime.now(UTC).isoformat()
    vol_conf = _volume_confirmation(bars, volume_type)
    results: list[PatternDetectionRecord] = []

    def _status(raw_confirmed: bool, raw_invalidated: bool = False) -> str:
        if raw_invalidated:
            return "INVALIDATED"
        if raw_confirmed and not stale_data:
            return "CONFIRMED"
        return "UNCONFIRMED"

    def _add(
        *,
        name: str,
        category: str,
        direction: str,
        start_iso: str,
        p_low: float,
        p_high: float,
        confirmed: bool,
        invalidated: bool = False,
        invalidation: float | None = None,
        sup: float | None = None,
        res: float | None = None,
        strength: float = 0.65,
        evidence: str,
        overlays: list[dict[str, Any]] | None = None,
    ) -> None:
        st = _status(confirmed, invalidated)
        if stale_data and confirmed:
            evidence = f"{evidence} [DOWNGRADED TO UNCONFIRMED: stale/closed-session data]"
        results.append(
            PatternDetectionRecord(
                pattern_id=_pat_id(instrument, provider, timeframe, name, start_iso, end_ts),
                instrument=instrument,
                market=market,
                provider=provider,
                timeframe=timeframe,
                pattern_name=name,
                pattern_category=category,
                direction=direction,
                detection_timestamp_utc=det_ts,
                start_candle_utc=start_iso,
                end_candle_utc=end_ts,
                price_low=round(p_low, 6),
                price_high=round(p_high, 6),
                support_level=round(sup, 6) if sup is not None else None,
                resistance_level=round(res, 6) if res is not None else None,
                confirmation_status=st,
                invalidation_level=round(invalidation, 6) if invalidation is not None else None,
                strength=round(max(0.0, min(1.0, strength)), 3),
                volume_confirmation=vol_conf,
                stale_data=stale_data,
                evidence=evidence,
                overlay_lines=overlays or [],
            )
        )

    # 1. Existing 14 Chart Formations (M03/M04, zero lookahead)
    fm_engine = ChartFormationEngine()
    for fm in fm_engine.detect_all(bars, swing_window=3):
        upper = float(fm.upper_boundary) if fm.upper_boundary is not None else last.high
        lower = float(fm.lower_boundary) if fm.lower_boundary is not None else last.low
        direction = (
            "BULLISH"
            if fm.formation_name in _BULLISH_FORMATIONS
            else "BEARISH"
            if fm.formation_name in _BEARISH_FORMATIONS
            else ("BULLISH" if fm.breakout_status == "BREAKOUT_UP" else "BEARISH" if fm.breakout_status == "BREAKDOWN_DOWN" else "NEUTRAL")
        )
        cat = "REVERSAL" if fm.formation_name in _REVERSAL_NAMES else "CONTINUATION"
        inv_flag = fm.breakout_status == "INVALIDATED"
        overlays = [
            {"price": round(upper, 6), "color": "#22d3ee", "title": f"{fm.formation_name} Upper", "style": "dashed"},
            {"price": round(lower, 6), "color": "#f59e0b", "title": f"{fm.formation_name} Lower/Neck", "style": "dashed"},
        ]
        if fm.invalidation_level is not None:
            overlays.append(
                {"price": round(float(fm.invalidation_level), 6), "color": "#f43f5e", "title": f"{fm.formation_name} Inv", "style": "dotted"}
            )
        _add(
            name=fm.formation_name,
            category=cat,
            direction=direction,
            start_iso=fm.start_timestamp_utc.isoformat(),
            p_low=lower,
            p_high=upper,
            confirmed=bool(fm.confirmed),
            invalidated=inv_flag,
            invalidation=float(fm.invalidation_level) if fm.invalidation_level is not None else None,
            sup=lower,
            res=upper,
            strength=0.78 if fm.confirmed else 0.55,
            evidence=fm.explanation,
            overlays=overlays,
        )

    # 2. Additional Classic Formations: Rounding Top/Bottom, Pennants, Cup & Handle
    if n >= 30:
        win = bars[-30:]
        w_closes = [c.close for c in win]
        first_avg = sum(w_closes[:6]) / 6.0
        mid_avg = sum(w_closes[12:18]) / 6.0
        last_avg = sum(w_closes[24:]) / 6.0
        rim = max(first_avg, last_avg)
        cup_bot = min(w_closes[8:22])
        depth_pct = (rim - cup_bot) / max(rim, 1e-12)
        if depth_pct >= 0.008 and mid_avg < first_avg * 0.996 and mid_avg < last_avg * 0.996:
            conf = last.close > max(c.high for c in win[-6:-1])
            _add(
                name="ROUNDING_BOTTOM",
                category="REVERSAL",
                direction="BULLISH",
                start_iso=win[0].timestamp_utc.isoformat(),
                p_low=cup_bot,
                p_high=rim,
                confirmed=conf,
                invalidation=cup_bot,
                sup=cup_bot,
                res=rim,
                strength=0.72 if conf else 0.52,
                evidence=f"U-shaped rounding base (rim {rim:.5f}, trough {cup_bot:.5f}, depth {depth_pct*100:.2f}%)",
                overlays=[
                    {"price": round(rim, 6), "color": "#10b981", "title": "Rounding Bottom Rim", "style": "dashed"},
                    {"price": round(cup_bot, 6), "color": "#f43f5e", "title": "Base Low", "style": "dotted"},
                ],
            )
            # Cup & Handle if right rim followed by small pullback (< 45% of cup depth)
            handle = bars[-6:]
            h_low = min(c.low for c in handle)
            h_high = max(c.high for c in handle)
            if h_low > cup_bot + (rim - cup_bot) * 0.55 and h_high <= rim * 1.01:
                _add(
                    name="CUP_AND_HANDLE",
                    category="CONTINUATION",
                    direction="BULLISH",
                    start_iso=win[0].timestamp_utc.isoformat(),
                    p_low=cup_bot,
                    p_high=rim,
                    confirmed=(last.close > h_high),
                    invalidation=h_low,
                    sup=h_low,
                    res=rim,
                    strength=0.76 if last.close > h_high else 0.56,
                    evidence=f"Cup depth {depth_pct*100:.2f}% with shallow handle pullback above {h_low:.5f}",
                    overlays=[
                        {"price": round(rim, 6), "color": "#10b981", "title": "Cup Rim", "style": "dashed"},
                        {"price": round(h_low, 6), "color": "#f59e0b", "title": "Handle Support", "style": "dotted"},
                    ],
                )

        trough_rim = min(first_avg, last_avg)
        dom_top = max(w_closes[8:22])
        inv_depth = (dom_top - trough_rim) / max(dom_top, 1e-12)
        if inv_depth >= 0.008 and mid_avg > first_avg * 1.004 and mid_avg > last_avg * 1.004:
            conf = last.close < min(c.low for c in win[-6:-1])
            _add(
                name="ROUNDING_TOP",
                category="REVERSAL",
                direction="BEARISH",
                start_iso=win[0].timestamp_utc.isoformat(),
                p_low=trough_rim,
                p_high=dom_top,
                confirmed=conf,
                invalidation=dom_top,
                sup=trough_rim,
                res=dom_top,
                strength=0.72 if conf else 0.52,
                evidence=f"Inverted dome rounding top (peak {dom_top:.5f}, rim {trough_rim:.5f}, depth {inv_depth*100:.2f}%)",
                overlays=[
                    {"price": round(trough_rim, 6), "color": "#f43f5e", "title": "Rounding Top Rim", "style": "dashed"},
                ],
            )
            handle = bars[-6:]
            h_high = max(c.high for c in handle)
            h_low = min(c.low for c in handle)
            if h_high < dom_top - (dom_top - trough_rim) * 0.55 and h_low >= trough_rim * 0.99:
                _add(
                    name="INVERSE_CUP_AND_HANDLE",
                    category="CONTINUATION",
                    direction="BEARISH",
                    start_iso=win[0].timestamp_utc.isoformat(),
                    p_low=trough_rim,
                    p_high=dom_top,
                    confirmed=(last.close < h_low),
                    invalidation=h_high,
                    sup=trough_rim,
                    res=h_high,
                    strength=0.76 if last.close < h_low else 0.56,
                    evidence=f"Inverse cup {inv_depth*100:.2f}% with shallow upward handle below {h_high:.5f}",
                )

    # Bull/Bear Pennant (impulse pole + converging range)
    if n >= 22:
        pole = (bars[-10].close - bars[-22].close) / max(bars[-22].close, 1e-12)
        pen_first = bars[-10:-5]
        pen_second = bars[-5:-1]
        r1 = max(c.high for c in pen_first) - min(c.low for c in pen_first)
        r2 = max(c.high for c in pen_second) - min(c.low for c in pen_second)
        pen_hi = max(c.high for c in bars[-10:-1])
        pen_lo = min(c.low for c in bars[-10:-1])
        if abs(pole) >= 0.012 and r1 > 0 and r2 < r1 * 0.72:
            if pole > 0:
                conf = last.close > pen_hi
                _add(
                    name="BULL_PENNANT",
                    category="CONTINUATION",
                    direction="BULLISH",
                    start_iso=bars[-22].timestamp_utc.isoformat(),
                    p_low=pen_lo,
                    p_high=pen_hi,
                    confirmed=conf,
                    invalidation=pen_lo,
                    sup=pen_lo,
                    res=pen_hi,
                    strength=0.75 if conf else 0.58,
                    evidence=f"Bullish impulse +{pole*100:.2f}% into converging pennant ({r2:.5f} < 72% of {r1:.5f})",
                )
            else:
                conf = last.close < pen_lo
                _add(
                    name="BEAR_PENNANT",
                    category="CONTINUATION",
                    direction="BEARISH",
                    start_iso=bars[-22].timestamp_utc.isoformat(),
                    p_low=pen_lo,
                    p_high=pen_hi,
                    confirmed=conf,
                    invalidation=pen_hi,
                    sup=pen_lo,
                    res=pen_hi,
                    strength=0.75 if conf else 0.58,
                    evidence=f"Bearish impulse {pole*100:.2f}% into converging pennant ({r2:.5f} < 72% of {r1:.5f})",
                )

    # 3. Existing 21 Candlestick Patterns (M03/M04, take only most recent 5 bars for active scan)
    cs_engine = CandlestickPatternEngine()
    cs_hits = [d for d in cs_engine.detect_all(bars) if d.candle_index >= n - 5]
    for d in cs_hits[-4:]:
        low_p = min(o["low"] for o in d.ohlc_involved)
        high_p = max(o["high"] for o in d.ohlc_involved)
        dir_str = d.direction.value if hasattr(d.direction, "value") else str(d.direction)
        _add(
            name=d.pattern_name,
            category="CANDLESTICK",
            direction=dir_str,
            start_iso=d.timestamp_utc.isoformat(),
            p_low=low_p,
            p_high=high_p,
            confirmed=bool(d.confirmed),
            invalidation=low_p if dir_str == "BULLISH" else high_p if dir_str == "BEARISH" else None,
            strength=float(d.strength),
            evidence=d.conditions,
        )

    # 4. Price-Action & SMC Structures (zero lookahead via confirmed swings)
    highs, lows = find_confirmed_swings(bars, window=3)
    if highs and lows:
        res = highs[-1]["price"]
        sup = lows[-1]["price"]
        if len(highs) >= 2 and len(lows) >= 2:
            if highs[-1]["price"] > highs[-2]["price"] and lows[-1]["price"] > lows[-2]["price"]:
                _add(
                    name="HH_HL_UPTREND",
                    category="PRICE_ACTION",
                    direction="BULLISH",
                    start_iso=bars[min(highs[-2]["index"], lows[-2]["index"])].timestamp_utc.isoformat(),
                    p_low=sup,
                    p_high=res,
                    confirmed=True,
                    invalidation=sup,
                    sup=sup,
                    res=res,
                    strength=0.72,
                    evidence=f"Higher high ({highs[-1]['price']:.5f} > {highs[-2]['price']:.5f}) & higher low ({lows[-1]['price']:.5f} > {lows[-2]['price']:.5f})",
                )
            elif highs[-1]["price"] < highs[-2]["price"] and lows[-1]["price"] < lows[-2]["price"]:
                _add(
                    name="LH_LL_DOWNTREND",
                    category="PRICE_ACTION",
                    direction="BEARISH",
                    start_iso=bars[min(highs[-2]["index"], lows[-2]["index"])].timestamp_utc.isoformat(),
                    p_low=sup,
                    p_high=res,
                    confirmed=True,
                    invalidation=res,
                    sup=sup,
                    res=res,
                    strength=0.72,
                    evidence=f"Lower high ({highs[-1]['price']:.5f} < {highs[-2]['price']:.5f}) & lower low ({lows[-1]['price']:.5f} < {lows[-2]['price']:.5f})",
                )
            if abs(highs[-1]["price"] - highs[-2]["price"]) / max(last.close, 1e-12) <= 0.0018:
                _add(
                    name="EQUAL_HIGHS",
                    category="SMC",
                    direction="NEUTRAL",
                    start_iso=bars[highs[-2]["index"]].timestamp_utc.isoformat(),
                    p_low=min(highs[-1]["price"], highs[-2]["price"]),
                    p_high=max(highs[-1]["price"], highs[-2]["price"]),
                    confirmed=True,
                    res=max(highs[-1]["price"], highs[-2]["price"]),
                    strength=0.62,
                    evidence="Equal highs liquidity pool resting above swing highs",
                    overlays=[{"price": round(res, 6), "color": "#a855f7", "title": "EQH Liquidity", "style": "dotted"}],
                )
            if abs(lows[-1]["price"] - lows[-2]["price"]) / max(last.close, 1e-12) <= 0.0018:
                _add(
                    name="EQUAL_LOWS",
                    category="SMC",
                    direction="NEUTRAL",
                    start_iso=bars[lows[-2]["index"]].timestamp_utc.isoformat(),
                    p_low=min(lows[-1]["price"], lows[-2]["price"]),
                    p_high=max(lows[-1]["price"], lows[-2]["price"]),
                    confirmed=True,
                    sup=min(lows[-1]["price"], lows[-2]["price"]),
                    strength=0.62,
                    evidence="Equal lows liquidity pool resting below swing lows",
                    overlays=[{"price": round(sup, 6), "color": "#a855f7", "title": "EQL Liquidity", "style": "dotted"}],
                )

        # Breakout / Breakdown / BOS / CHoCH / False Breakout / Retest / Liquidity Sweep
        if last.close > res:
            is_bos = len(highs) >= 2 and highs[-1]["price"] >= highs[-2]["price"]
            _add(
                name="BOS_BULLISH" if is_bos else "CHOCH_BULLISH",
                category="SMC",
                direction="BULLISH",
                start_iso=bars[highs[-1]["index"]].timestamp_utc.isoformat(),
                p_low=sup,
                p_high=last.close,
                confirmed=True,
                invalidation=res,
                sup=sup,
                res=res,
                strength=0.80,
                evidence=f"Closed above prior confirmed swing high {res:.5f}",
                overlays=[{"price": round(res, 6), "color": "#10b981", "title": "BOS/Breakout Level", "style": "solid"}],
            )
            _add(
                name="BREAKOUT",
                category="PRICE_ACTION",
                direction="BULLISH",
                start_iso=bars[highs[-1]["index"]].timestamp_utc.isoformat(),
                p_low=res,
                p_high=last.close,
                confirmed=True,
                invalidation=res,
                sup=sup,
                res=res,
                strength=0.78,
                evidence=f"Bullish close breakout above resistance {res:.5f}",
            )
        elif last.close < sup:
            is_bos = len(lows) >= 2 and lows[-1]["price"] <= lows[-2]["price"]
            _add(
                name="BOS_BEARISH" if is_bos else "CHOCH_BEARISH",
                category="SMC",
                direction="BEARISH",
                start_iso=bars[lows[-1]["index"]].timestamp_utc.isoformat(),
                p_low=last.close,
                p_high=sup,
                confirmed=True,
                invalidation=sup,
                sup=sup,
                res=res,
                strength=0.80,
                evidence=f"Closed below prior confirmed swing low {sup:.5f}",
                overlays=[{"price": round(sup, 6), "color": "#f43f5e", "title": "BOS/Breakdown Level", "style": "solid"}],
            )
            _add(
                name="BREAKDOWN",
                category="PRICE_ACTION",
                direction="BEARISH",
                start_iso=bars[lows[-1]["index"]].timestamp_utc.isoformat(),
                p_low=last.close,
                p_high=sup,
                confirmed=True,
                invalidation=sup,
                sup=sup,
                res=res,
                strength=0.78,
                evidence=f"Bearish close breakdown below support {sup:.5f}",
            )
        if last.high > res and last.close < res:
            _add(
                name="LIQUIDITY_SWEEP_HIGH",
                category="SMC",
                direction="BEARISH",
                start_iso=bars[-1].timestamp_utc.isoformat(),
                p_low=last.close,
                p_high=last.high,
                confirmed=True,
                invalidation=last.high,
                res=res,
                strength=0.74,
                evidence=f"Wick pierced swing high {res:.5f} (high {last.high:.5f}) and closed back below",
                overlays=[{"price": round(res, 6), "color": "#f59e0b", "title": "Swept High", "style": "dashed"}],
            )
        if last.low < sup and last.close > sup:
            _add(
                name="LIQUIDITY_SWEEP_LOW",
                category="SMC",
                direction="BULLISH",
                start_iso=bars[-1].timestamp_utc.isoformat(),
                p_low=last.low,
                p_high=last.close,
                confirmed=True,
                invalidation=last.low,
                sup=sup,
                strength=0.74,
                evidence=f"Wick pierced swing low {sup:.5f} (low {last.low:.5f}) and closed back above",
                overlays=[{"price": round(sup, 6), "color": "#10b981", "title": "Swept Low", "style": "dashed"}],
            )

        # Fair Value Gap (last 10 bars)
        for i in range(max(2, n - 10), n):
            if bars[i].low > bars[i - 2].high:
                _add(
                    name="FVG_BULLISH",
                    category="SMC",
                    direction="BULLISH",
                    start_iso=bars[i - 2].timestamp_utc.isoformat(),
                    p_low=bars[i - 2].high,
                    p_high=bars[i].low,
                    confirmed=True,
                    sup=bars[i - 2].high,
                    res=bars[i].low,
                    strength=0.64,
                    evidence=f"Bullish Fair Value Gap [{bars[i-2].high:.5f}..{bars[i].low:.5f}]",
                    overlays=[
                        {"price": round(bars[i - 2].high, 6), "color": "#10b981", "title": "Bull FVG Low", "style": "dotted"},
                        {"price": round(bars[i].low, 6), "color": "#10b981", "title": "Bull FVG High", "style": "dotted"},
                    ],
                )
                break
            if bars[i].high < bars[i - 2].low:
                _add(
                    name="FVG_BEARISH",
                    category="SMC",
                    direction="BEARISH",
                    start_iso=bars[i - 2].timestamp_utc.isoformat(),
                    p_low=bars[i].high,
                    p_high=bars[i - 2].low,
                    confirmed=True,
                    sup=bars[i].high,
                    res=bars[i - 2].low,
                    strength=0.64,
                    evidence=f"Bearish Fair Value Gap [{bars[i].high:.5f}..{bars[i-2].low:.5f}]",
                    overlays=[
                        {"price": round(bars[i].high, 6), "color": "#f43f5e", "title": "Bear FVG Low", "style": "dotted"},
                        {"price": round(bars[i - 2].low, 6), "color": "#f43f5e", "title": "Bear FVG High", "style": "dotted"},
                    ],
                )
                break

    return results


class MultiMarketPatternScanner:
    """Runs automated pattern scanning across Crypto Spot/Futures, biquote FX & MT5 and persists to SQLite."""

    def __init__(self, services: Any) -> None:
        self.services = services
        self.patterns: list[PatternDetectionRecord] = []
        self.last_scan_stats: dict[str, Any] = {
            "total_supported": 0,
            "instruments_scanned": 0,
            "instruments_waiting": 0,
            "stale_instruments": 0,
            "last_scan_utc": None,
        }
        self._db_ready = False

    def _ensure_db(self) -> None:
        sq = getattr(self.services, "sqlite", None)
        if sq is None or self._db_ready:
            return
        try:
            conn = sq._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS mm_detected_patterns (
                        pattern_id TEXT PRIMARY KEY,
                        instrument TEXT NOT NULL,
                        market TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        timeframe TEXT NOT NULL,
                        pattern_name TEXT NOT NULL,
                        pattern_category TEXT NOT NULL,
                        direction TEXT NOT NULL,
                        confirmation_status TEXT NOT NULL,
                        strength REAL NOT NULL,
                        stale_data INTEGER NOT NULL DEFAULT 0,
                        payload_json TEXT NOT NULL,
                        detected_at_utc TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_mm_pat_sym ON mm_detected_patterns(instrument, timeframe);
                    """
                )
            finally:
                conn.close()
            self._db_ready = True
        except Exception as exc:
            logger.debug("mm_detected_patterns init warning: {}", exc)

    def _persist(self, rows: list[PatternDetectionRecord]) -> None:
        sq = getattr(self.services, "sqlite", None)
        if sq is None:
            return
        self._ensure_db()
        try:
            with sq.transaction() as conn:
                if rows:
                    conn.executemany(
                        """
                        INSERT INTO mm_detected_patterns (
                            pattern_id, instrument, market, provider, timeframe,
                            pattern_name, pattern_category, direction, confirmation_status,
                            strength, stale_data, payload_json, detected_at_utc
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(pattern_id) DO UPDATE SET
                            confirmation_status=excluded.confirmation_status,
                            strength=excluded.strength,
                            stale_data=excluded.stale_data,
                            payload_json=excluded.payload_json,
                            detected_at_utc=excluded.detected_at_utc;
                        """,
                        [
                            (
                                r.pattern_id,
                                r.instrument,
                                r.market,
                                r.provider,
                                r.timeframe,
                                r.pattern_name,
                                r.pattern_category,
                                r.direction,
                                r.confirmation_status,
                                r.strength,
                                1 if r.stale_data else 0,
                                json.dumps(r.model_dump(mode="json"), default=str),
                                r.detection_timestamp_utc,
                            )
                            for r in rows
                        ],
                    )
        except Exception as exc:
            logger.debug("mm_detected_patterns persist warning: {}", exc)

    async def scan_universe(
        self,
        timeframes: tuple[str, ...] = ("M15", "H1", "H4"),
        targets: list[tuple[str, str, str]] | None = None,
    ) -> dict[str, Any]:
        """Scan representative Crypto Spot, Crypto Futures, biquote Forex & MT5 symbols."""
        from app.data_intelligence.connectors import USER_AGENT
        from app.data_intelligence.multi_market import TF_TO_BINANCE, detect_fx_session

        if targets is None:
            targets = [
                ("BTCUSDT", "CRYPTO_SPOT", "binance_spot_public"),
                ("ETHUSDT", "CRYPTO_SPOT", "binance_spot_public"),
                ("1INCHUSDT", "CRYPTO_SPOT", "binance_spot_public"),
                ("SOLUSDT", "CRYPTO_SPOT", "binance_spot_public"),
                ("BNBUSDT", "CRYPTO_SPOT", "binance_spot_public"),
                ("BTCUSDT", "CRYPTO_FUTURES", "binance_futures_public"),
                ("ETHUSDT", "CRYPTO_FUTURES", "binance_futures_public"),
                ("EURUSD", "FOREX", "biquote_market_data"),
                ("GBPUSD", "FOREX", "biquote_market_data"),
                ("USDJPY", "FOREX", "biquote_market_data"),
                ("XAUUSD", "MT5_BROKER", "mt5_broker_terminal"),
            ]

        import uuid as _uuid

        scan_id = f"pat-scan-{_uuid.uuid4().hex[:8]}"
        scan_start_utc = datetime.now(UTC).isoformat()
        fx_closed = detect_fx_session()["market_closed_weekend"]
        di = getattr(self.services, "data_intelligence", None)
        all_found: list[PatternDetectionRecord] = []
        stale_cnt = 0
        closed_cnt = 0
        scanned_cnt = 0
        data_ok_pairs = 0
        data_failed_pairs = 0
        analysis_completed_pairs = 0
        failure_reasons: dict[str, int] = {}

        async with httpx.AsyncClient(timeout=12.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
            for sym, mkt, prov in targets:
                scanned_cnt += 1
                is_stale = fx_closed and mkt in ("FOREX", "METALS", "MT5_BROKER")
                if is_stale:
                    stale_cnt += 1
                    closed_cnt += 1
                for tf in timeframes:
                    bars: list[NormalizedCandle] = []
                    vol_type = "UNAVAILABLE"
                    try:
                        if prov == "mt5_broker_terminal":
                            res = self.services.market_data.fetch_candles(sym, tf, count=140)
                            bars = list(res.get("valid_candles") or [])
                            vol_type = "TICK_VOLUME"
                        elif di is not None and prov in di.connectors:
                            recs = await di.connectors[prov].fetch_candles(
                                client, sym, timeframe=TF_TO_BINANCE.get(tf, "1h"), limit=140, raise_on_error=True
                            )
                            vol_type = (
                                "EXCHANGE_BASE"
                                if prov == "binance_spot_public"
                                else "EXCHANGE_FUTURES_CONTRACTS"
                                if prov == "binance_futures_public"
                                else "TICK_VOLUME"
                            )
                            for r in recs:
                                p = r.payload
                                raw_v = float(p.get("volume") or 0.0)
                                bars.append(
                                    NormalizedCandle(
                                        broker_symbol=r.original_symbol,
                                        internal_symbol=r.normalized_symbol,
                                        timeframe=tf,
                                        timestamp_utc=r.event_timestamp_utc,
                                        open=float(p["open"]),
                                        high=float(p["high"]),
                                        low=float(p["low"]),
                                        close=float(p["close"]),
                                        tick_volume=int(p.get("tick_volume") or raw_v) if not vol_type.startswith("EXCHANGE_") else 0,
                                        real_volume=int(round(raw_v)) if vol_type.startswith("EXCHANGE_") else None,
                                        data_source=prov,
                                        validity_status=DataValidityStatus.VALID,
                                    )
                                )
                    except Exception as exc:
                        data_failed_pairs += 1
                        rk = f"{prov}:{type(exc).__name__}"
                        failure_reasons[rk] = failure_reasons.get(rk, 0) + 1
                        logger.debug("Pattern scan fetch failed for {} {} {}: {}", sym, prov, tf, exc)
                        continue

                    if bars:
                        data_ok_pairs += 1
                        all_found.extend(
                            detect_patterns_for_candles(
                                bars,
                                instrument=sym,
                                market=mkt,
                                provider=prov,
                                timeframe=tf,
                                volume_type=vol_type,
                                stale_data=is_stale,
                            )
                        )
                        analysis_completed_pairs += 1
                    else:
                        data_failed_pairs += 1
                        rk = f"{prov}:EMPTY_CANDLES"
                        failure_reasons[rk] = failure_reasons.get(rk, 0) + 1

        all_found.sort(key=lambda r: (r.confirmation_status == "CONFIRMED", r.strength), reverse=True)
        self.patterns = all_found
        self._persist(all_found)
        total_sup = 0
        if di is not None and hasattr(di, "multi_market"):
            total_sup = int(di.multi_market.get_overview().get("totals", {}).get("total_supported_instruments") or 0)
        self.last_scan_stats = {
            "scan_id": scan_id,
            "scan_start_utc": scan_start_utc,
            "scan_end_utc": datetime.now(UTC).isoformat(),
            "total_supported": total_sup,
            "total_selected": len(targets),
            "instruments_scanned": scanned_cnt,
            "instruments_waiting": max(0, total_sup - scanned_cnt),
            "data_ok_series": data_ok_pairs,
            "data_failed_series": data_failed_pairs,
            "analysis_completed_series": analysis_completed_pairs,
            "closed_instruments": closed_cnt,
            "stale_instruments": stale_cnt,
            "patterns_detected": len(all_found),
            "bullish_patterns": sum(1 for p in all_found if p.direction == "BULLISH"),
            "bearish_patterns": sum(1 for p in all_found if p.direction == "BEARISH"),
            "confirmed_patterns": sum(1 for p in all_found if p.confirmation_status == "CONFIRMED"),
            "unconfirmed_patterns": sum(1 for p in all_found if p.confirmation_status == "UNCONFIRMED"),
            "invalidated_patterns": sum(1 for p in all_found if p.confirmation_status == "INVALIDATED"),
            "failure_reasons": failure_reasons,
            "last_scan_utc": datetime.now(UTC).isoformat(),
        }
        return {"stats": self.last_scan_stats, "count": len(all_found)}

    def query(
        self,
        *,
        market: str | None = None,
        provider: str | None = None,
        pattern_category: str | None = None,
        direction: str | None = None,
        timeframe: str | None = None,
        confirmation: str | None = None,
        min_strength: float = 0.0,
        search: str | None = None,
        limit: int = 200,
    ) -> dict[str, Any]:
        items = list(self.patterns)
        if market and market.upper() != "ALL":
            mq = market.upper()
            if mq == "CRYPTO":
                items = [p for p in items if "CRYPTO" in p.market]
            else:
                items = [p for p in items if p.market == mq]
        if provider and provider.upper() != "ALL":
            items = [p for p in items if p.provider == provider]
        if pattern_category and pattern_category.upper() != "ALL":
            items = [p for p in items if p.pattern_category == pattern_category.upper()]
        if direction and direction.upper() != "ALL":
            items = [p for p in items if p.direction == direction.upper()]
        if timeframe and timeframe.upper() != "ALL":
            items = [p for p in items if p.timeframe == timeframe.upper()]
        if confirmation and confirmation.upper() != "ALL":
            items = [p for p in items if p.confirmation_status == confirmation.upper()]
        if min_strength > 0:
            items = [p for p in items if p.strength >= min_strength]
        if search:
            sq = search.strip().upper()
            items = [p for p in items if sq in p.instrument.upper() or sq in p.pattern_name.upper()]
        return {
            "stats": self.last_scan_stats,
            "total": len(items),
            "patterns": [p.model_dump(mode="json") for p in items[:limit]],
        }

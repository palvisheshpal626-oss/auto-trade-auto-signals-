"""Unified Multi-Market Intelligence Engine (Crypto Spot + Futures + Forex + MT5 + Calendar).

Extends the existing DataIntelligenceEngine and M01-M24 architecture without duplicating
broker execution or modifying M18/M19 safety rules. External market-data integrations
are strictly read-only; analytical reference levels are always flagged non-executable.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import websockets
from loguru import logger
from pydantic import BaseModel, Field

from app.data_intelligence.connectors import (
    USER_AGENT,
    BinanceFuturesConnector,
    BinancePublicConnector,
    BiquoteMarketDataConnector,
)

MAJOR_FX_CURRENCIES = ("USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD")
FX_STRENGTH_PAIRS = (
    "EURUSD",
    "GBPUSD",
    "AUDUSD",
    "NZDUSD",
    "USDJPY",
    "USDCHF",
    "USDCAD",
    "EURGBP",
    "EURJPY",
    "GBPJPY",
    "AUDJPY",
)
CORE_CRYPTO_WATCH = (
    "BTCUSDT",
    "ETHUSDT",
    "BNBUSDT",
    "SOLUSDT",
    "XRPUSDT",
    "ADAUSDT",
    "DOGEUSDT",
    "AVAXUSDT",
    "LINKUSDT",
    "DOTUSDT",
)
PRIORITY_TIMEFRAMES = ("M5", "M15", "M30", "H1", "H4", "D1")
TF_TO_BINANCE = {"M1": "1m", "M5": "5m", "M15": "15m", "M30": "30m", "H1": "1h", "H4": "4h", "D1": "1d", "W1": "1w"}


# ---------------------------------------------------------------------------
# Unified Normalized Pydantic Models
# ---------------------------------------------------------------------------


class UnifiedMarketRecord(BaseModel):
    provider: str
    market: str  # CRYPTO_SPOT | CRYPTO_FUTURES | FOREX | METALS | INDICES | CRYPTO_CFD | MT5_BROKER
    instrument: str
    original_symbol: str
    normalized_symbol: str
    data_type: str  # QUOTE | CANDLE | STATS | DERIVATIVES
    bid: float | None = None
    ask: float | None = None
    mid: float | None = None
    last_price: float | None = None
    spread: float | None = None
    change_24h_pct: float | None = None
    volume: float | None = None
    volume_type: str = "UNAVAILABLE"  # EXCHANGE_BASE | EXCHANGE_FUTURES_CONTRACTS | TICK_VOLUME | UNAVAILABLE
    timestamp_utc: datetime
    original_timestamp: str | None = None
    timezone: str = "UTC"
    timeframe: str | None = None
    ohlcv: dict[str, Any] | None = None
    source_status: str = "HEALTHY"
    freshness_seconds: float | None = None
    market_state: str = "UNKNOWN"  # OPEN | CLOSED | UNKNOWN
    data_quality: str = "VALID"  # VALID | STALE | PARTIAL | INVALID
    metadata: dict[str, Any] = Field(default_factory=dict)


class ScanGroupState(BaseModel):
    group: str
    provider: str
    scan_id: str | None = None
    total_available: int = 0
    total_scanned: int = 0
    currently_scanning: str | None = None
    succeeded: int = 0
    skipped: int = 0
    failed: int = 0
    stale: int = 0
    opportunity_count: int = 0
    last_scan_start_utc: str | None = None
    last_scan_end_utc: str | None = None
    duration_ms: float = 0.0
    next_scan_utc: str | None = None
    cursor: int = 0
    last_error: str | None = None


# ---------------------------------------------------------------------------
# Pure Math Indicators, Market Structure & SMC (No fabricated order flow)
# ---------------------------------------------------------------------------


def _sma(values: list[float], period: int) -> float | None:
    if len(values) < period or period <= 0:
        return None
    return sum(values[-period:]) / period


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period or period <= 0:
        return None
    k = 2.0 / (period + 1.0)
    val = sum(values[:period]) / period
    for v in values[period:]:
        val = v * k + val * (1.0 - k)
    return val


def _rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) <= period:
        return None
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        if d >= 0:
            gains += d
        else:
            losses -= d
    ag = gains / period
    al = losses / period
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (period - 1) + (d if d > 0 else 0.0)) / period
        al = (al * (period - 1) + (-d if d < 0 else 0.0)) / period
    if al == 0:
        return 100.0
    return 100.0 - (100.0 / (1.0 + ag / al))


def _macd(closes: list[float]) -> tuple[float | None, float | None, float | None]:
    if len(closes) < 35:
        return None, None, None
    macd_series: list[float] = []
    k12, k26 = 2.0 / 13.0, 2.0 / 27.0
    e12 = sum(closes[:12]) / 12.0
    e26 = sum(closes[:26]) / 26.0
    for i in range(12, 26):
        e12 = closes[i] * k12 + e12 * (1.0 - k12)
    macd_series.append(e12 - e26)
    for i in range(26, len(closes)):
        e12 = closes[i] * k12 + e12 * (1.0 - k12)
        e26 = closes[i] * k26 + e26 * (1.0 - k26)
        macd_series.append(e12 - e26)
    if len(macd_series) < 9:
        return macd_series[-1], None, None
    sig = _ema(macd_series, 9)
    val = macd_series[-1]
    hist = (val - sig) if sig is not None else None
    return val, sig, hist


def _atr(bars: list[dict[str, float]], period: int = 14) -> float | None:
    if len(bars) <= period:
        return None
    trs = [
        max(
            bars[i]["high"] - bars[i]["low"],
            abs(bars[i]["high"] - bars[i - 1]["close"]),
            abs(bars[i]["low"] - bars[i - 1]["close"]),
        )
        for i in range(1, len(bars))
    ]
    val = sum(trs[:period]) / period
    for tr in trs[period:]:
        val = (val * (period - 1) + tr) / period
    return val


def _bollinger(closes: list[float], period: int = 20, mult: float = 2.0) -> dict[str, float | None]:
    if len(closes) < period:
        return {"upper": None, "mid": None, "lower": None, "bandwidth_pct": None}
    window = closes[-period:]
    mid = sum(window) / period
    var = sum((x - mid) ** 2 for x in window) / period
    std = math.sqrt(var)
    upper = mid + mult * std
    lower = mid - mult * std
    bw = ((upper - lower) / mid * 100.0) if mid > 0 else None
    return {"upper": upper, "mid": mid, "lower": lower, "bandwidth_pct": bw}


def _stochastic(bars: list[dict[str, float]], k_period: int = 14, d_period: int = 3) -> tuple[float | None, float | None]:
    if len(bars) < k_period + d_period:
        return None, None
    ks: list[float] = []
    for i in range(k_period - 1, len(bars)):
        w = bars[i - k_period + 1 : i + 1]
        hi = max(b["high"] for b in w)
        lo = min(b["low"] for b in w)
        cl = bars[i]["close"]
        ks.append(50.0 if hi == lo else (cl - lo) / (hi - lo) * 100.0)
    k_val = ks[-1]
    d_val = sum(ks[-d_period:]) / d_period
    return k_val, d_val


def _adx(bars: list[dict[str, float]], period: int = 14) -> float | None:
    if len(bars) < period * 2 + 1:
        return None
    trs, pdm, ndm = [], [], []
    for i in range(1, len(bars)):
        up = bars[i]["high"] - bars[i - 1]["high"]
        dn = bars[i - 1]["low"] - bars[i]["low"]
        pdm.append(up if (up > dn and up > 0) else 0.0)
        ndm.append(dn if (dn > up and dn > 0) else 0.0)
        trs.append(
            max(
                bars[i]["high"] - bars[i]["low"],
                abs(bars[i]["high"] - bars[i - 1]["close"]),
                abs(bars[i]["low"] - bars[i - 1]["close"]),
            )
        )
    tr_s = sum(trs[:period])
    p_s = sum(pdm[:period])
    n_s = sum(ndm[:period])
    dxs: list[float] = []
    for i in range(period, len(trs)):
        tr_s = tr_s - (tr_s / period) + trs[i]
        p_s = p_s - (p_s / period) + pdm[i]
        n_s = n_s - (n_s / period) + ndm[i]
        if tr_s <= 0:
            continue
        pdi = 100.0 * p_s / tr_s
        ndi = 100.0 * n_s / tr_s
        denom = pdi + ndi
        dxs.append(100.0 * abs(pdi - ndi) / denom if denom > 0 else 0.0)
    if len(dxs) < period:
        return None
    adx_val = sum(dxs[:period]) / period
    for dx in dxs[period:]:
        adx_val = (adx_val * (period - 1) + dx) / period
    return adx_val


def analyze_ohlcv_bars(
    bars: list[dict[str, float]],
    *,
    timeframe: str,
    volume_type: str = "UNAVAILABLE",
) -> dict[str, Any]:
    """Compute indicators, market structure, SMC events, and regime from chronological bars."""
    if len(bars) < 35:
        return {
            "timeframe": timeframe,
            "available": False,
            "bar_count": len(bars),
            "direction": "INSUFFICIENT_DATA",
            "regime": "UNCERTAIN",
            "volume_type": volume_type,
        }

    closes = [b["close"] for b in bars]
    highs = [b["high"] for b in bars]
    lows = [b["low"] for b in bars]
    vols = [b.get("volume", 0.0) for b in bars]
    last_close = closes[-1]

    ema20 = _ema(closes, 20)
    ema50 = _ema(closes, 50)
    ema200 = _ema(closes, 200) if len(closes) >= 200 else None
    sma20 = _sma(closes, 20)
    sma50 = _sma(closes, 50)
    rsi14 = _rsi(closes, 14)
    macd_val, macd_sig, macd_hist = _macd(closes)
    atr14 = _atr(bars, 14)
    bb = _bollinger(closes, 20, 2.0)
    adx14 = _adx(bars, 14)
    stoch_k, stoch_d = _stochastic(bars, 14, 3)

    # VWAP only when genuine exchange volume is present (never fake on FX tick volume)
    is_real_exchange_vol = volume_type.startswith("EXCHANGE_")
    vwap = None
    vol_spike_ratio = None
    if is_real_exchange_vol and sum(vols[-24:]) > 0:
        w = bars[-24:]
        num = sum(((b["high"] + b["low"] + b["close"]) / 3.0) * b.get("volume", 0.0) for b in w)
        den = sum(b.get("volume", 0.0) for b in w)
        vwap = (num / den) if den > 0 else None
    if len(vols) >= 21:
        base_avg = sum(vols[-21:-1]) / 20.0
        if base_avg > 0:
            # compare last closed bar (or forming bar if higher)
            vol_spike_ratio = round(max(vols[-1], vols[-2]) / base_avg, 2)

    # Swings (fractal pivots, radius=2)
    swing_highs: list[tuple[int, float]] = []
    swing_lows: list[tuple[int, float]] = []
    for i in range(2, len(bars) - 2):
        if highs[i] > max(highs[i - 2], highs[i - 1], highs[i + 1], highs[i + 2]):
            swing_highs.append((i, highs[i]))
        if lows[i] < min(lows[i - 2], lows[i - 1], lows[i + 1], lows[i + 2]):
            swing_lows.append((i, lows[i]))

    structure_tags: list[str] = []
    if len(swing_highs) >= 2:
        structure_tags.append("HH" if swing_highs[-1][1] > swing_highs[-2][1] else "LH")
    if len(swing_lows) >= 2:
        structure_tags.append("HL" if swing_lows[-1][1] > swing_lows[-2][1] else "LL")

    resistance = swing_highs[-1][1] if swing_highs else max(highs[-20:])
    support = swing_lows[-1][1] if swing_lows else min(lows[-20:])
    range_mid = (resistance + support) / 2.0
    zone = "PREMIUM" if last_close > range_mid else "DISCOUNT"

    # SMC events (BOS, CHoCH, Equal High/Low, Liquidity Sweep, FVG)
    smc_events: list[str] = []
    prior_res = swing_highs[-1][1] if swing_highs else None
    prior_sup = swing_lows[-1][1] if swing_lows else None
    if prior_res is not None and last_close > prior_res:
        smc_events.append("BOS_BULLISH" if "HH" in structure_tags or "HL" in structure_tags else "CHOCH_BULLISH")
    if prior_sup is not None and last_close < prior_sup:
        smc_events.append("BOS_BEARISH" if "LH" in structure_tags or "LL" in structure_tags else "CHOCH_BEARISH")
    if prior_res is not None and highs[-1] > prior_res and last_close < prior_res:
        smc_events.append("LIQUIDITY_SWEEP_HIGH")
    if prior_sup is not None and lows[-1] < prior_sup and last_close > prior_sup:
        smc_events.append("LIQUIDITY_SWEEP_LOW")
    if len(swing_highs) >= 2 and abs(swing_highs[-1][1] - swing_highs[-2][1]) / max(last_close, 1e-9) < 0.0015:
        smc_events.append("EQUAL_HIGHS")
    if len(swing_lows) >= 2 and abs(swing_lows[-1][1] - swing_lows[-2][1]) / max(last_close, 1e-9) < 0.0015:
        smc_events.append("EQUAL_LOWS")

    fvg_count = 0
    for i in range(max(2, len(bars) - 15), len(bars)):
        if lows[i] > highs[i - 2] or highs[i] < lows[i - 2]:
            fvg_count += 1
    if fvg_count:
        smc_events.append(f"FVG_ACTIVE_{fvg_count}")

    # Breakout / volatility regime
    vol_state = "NORMAL"
    if bb["bandwidth_pct"] is not None:
        prev_closes = closes[:-5]
        prev_bb = _bollinger(prev_closes, 20, 2.0)
        if prev_bb["bandwidth_pct"] and bb["bandwidth_pct"] > prev_bb["bandwidth_pct"] * 1.25:
            vol_state = "EXPANSION"
        elif prev_bb["bandwidth_pct"] and bb["bandwidth_pct"] < prev_bb["bandwidth_pct"] * 0.78:
            vol_state = "CONTRACTION"

    # Directional bias (multi-indicator confluence — never single indicator)
    bull_pts = 0
    bear_pts = 0
    if ema20 is not None and ema50 is not None:
        if last_close > ema20 > ema50:
            bull_pts += 2
        elif last_close < ema20 < ema50:
            bear_pts += 2
        elif ema20 > ema50:
            bull_pts += 1
        elif ema20 < ema50:
            bear_pts += 1
    if macd_hist is not None:
        if macd_hist > 0:
            bull_pts += 1
        elif macd_hist < 0:
            bear_pts += 1
    if rsi14 is not None:
        if 52 <= rsi14 <= 72:
            bull_pts += 1
        elif 28 <= rsi14 <= 48:
            bear_pts += 1
    if "HH" in structure_tags and "HL" in structure_tags:
        bull_pts += 1
    elif "LH" in structure_tags and "LL" in structure_tags:
        bear_pts += 1

    if bull_pts >= 4 and bear_pts <= 1:
        direction = "BULLISH"
    elif bear_pts >= 4 and bull_pts <= 1:
        direction = "BEARISH"
    else:
        direction = "NEUTRAL"

    # Regime classification
    if vol_state == "EXPANSION" and any("BOS_" in e for e in smc_events):
        regime = "BREAKOUT"
    elif adx14 is not None and adx14 >= 25.0 and direction == "BULLISH":
        regime = "TRENDING_UP"
    elif adx14 is not None and adx14 >= 25.0 and direction == "BEARISH":
        regime = "TRENDING_DOWN"
    elif vol_state == "CONTRACTION":
        regime = "CONSOLIDATION"
    elif adx14 is not None and adx14 < 18.0:
        regime = "RANGE"
    else:
        regime = "TRANSITIONAL"

    # Order block candidate (last opposing candle before recent impulse)
    ob_note = None
    if len(bars) >= 6:
        recent = bars[-6:-1]
        for idx in range(len(recent) - 1, -1, -1):
            b = recent[idx]
            if direction == "BULLISH" and b["close"] < b["open"]:
                ob_note = f"BULLISH_OB [{round(b['low'], 6)}..{round(b['high'], 6)}]"
                break
            if direction == "BEARISH" and b["close"] > b["open"]:
                ob_note = f"BEARISH_OB [{round(b['low'], 6)}..{round(b['high'], 6)}]"
                break

    def _r(x: float | None, d: int = 6) -> float | None:
        return round(x, d) if x is not None and math.isfinite(x) else None

    return {
        "timeframe": timeframe,
        "available": True,
        "bar_count": len(bars),
        "close": _r(last_close, 8),
        "direction": direction,
        "regime": regime,
        "bull_points": bull_pts,
        "bear_points": bear_pts,
        "ema20": _r(ema20, 8),
        "ema50": _r(ema50, 8),
        "ema200": _r(ema200, 8),
        "sma20": _r(sma20, 8),
        "sma50": _r(sma50, 8),
        "rsi14": _r(rsi14, 2),
        "macd": _r(macd_val, 8),
        "macd_signal": _r(macd_sig, 8),
        "macd_hist": _r(macd_hist, 8),
        "atr14": _r(atr14, 8),
        "adx14": _r(adx14, 2),
        "stoch_k": _r(stoch_k, 2),
        "stoch_d": _r(stoch_d, 2),
        "bb_upper": _r(bb["upper"], 8),
        "bb_mid": _r(bb["mid"], 8),
        "bb_lower": _r(bb["lower"], 8),
        "bb_bandwidth_pct": _r(bb["bandwidth_pct"], 3),
        "vwap": _r(vwap, 8),
        "volume_type": volume_type,
        "volume_spike_ratio": vol_spike_ratio,
        "volatility_state": vol_state,
        "structure": structure_tags,
        "support": _r(support, 8),
        "resistance": _r(resistance, 8),
        "premium_discount_zone": zone,
        "smc_events": smc_events,
        "order_block_ref": ob_note,
    }


def detect_fx_session(now_utc: datetime | None = None) -> dict[str, Any]:
    now = now_utc or datetime.now(UTC)
    wd = now.weekday()  # Mon=0 .. Sun=6
    h = now.hour + now.minute / 60.0
    # Forex closed from Fri ~22:00 UTC to Sun ~22:00 UTC
    is_weekend_closed = (wd == 4 and h >= 22.0) or (wd == 5) or (wd == 6 and h < 22.0)
    sessions: list[str] = []
    if not is_weekend_closed:
        if 0.0 <= h < 9.0:
            sessions.append("ASIAN")
        if 7.0 <= h < 16.0:
            sessions.append("LONDON")
        if 12.0 <= h < 21.0:
            sessions.append("NEW_YORK")
    overlaps: list[str] = []
    if "ASIAN" in sessions and "LONDON" in sessions:
        overlaps.append("TOKYO_LONDON_OVERLAP")
    if "LONDON" in sessions and "NEW_YORK" in sessions:
        overlaps.append("LONDON_NEW_YORK_OVERLAP")
    return {
        "utc_time": now.isoformat(),
        "weekday": now.strftime("%A"),
        "market_closed_weekend": is_weekend_closed,
        "active_sessions": sessions,
        "active_overlaps": overlaps,
        "label": "WEEKEND_CLOSED" if is_weekend_closed else (" + ".join(sessions) or "OFF_HOURS"),
    }


# ---------------------------------------------------------------------------
# Main Multi-Market Intelligence Coordinator
# ---------------------------------------------------------------------------


class MultiMarketIntelligenceEngine:
    """Coordinates dynamic discovery, scanning, MTF/Crypto/Forex analysis, ranking & persistence."""

    def __init__(self, data_intelligence: Any, sqlite: Any = None, news_macro: Any = None) -> None:
        self.di = data_intelligence
        self.sqlite = sqlite
        self.news_macro = news_macro

        self.binance_spot: BinancePublicConnector = self.di.connectors["binance_spot_public"]
        self.binance_futures: BinanceFuturesConnector = self.di.connectors["binance_futures_public"]
        self.biquote: BiquoteMarketDataConnector = self.di.connectors["biquote_market_data"]

        # Discovered dynamic catalogs
        self.instruments: dict[str, list[dict[str, Any]]] = {
            "CRYPTO_SPOT": [],
            "CRYPTO_FUTURES": [],
            "FOREX_BIQUOTE": [],
        }
        # Latest normalized quotes/snapshots keyed by (group, symbol)
        self.snapshots: dict[str, dict[str, UnifiedMarketRecord]] = {
            "CRYPTO_SPOT": {},
            "CRYPTO_FUTURES": {},
            "FOREX_BIQUOTE": {},
        }
        self.analysis_cache: dict[str, dict[str, Any]] = {}
        self.crypto_intel_cache: dict[str, dict[str, Any]] = {}
        self.forex_overview_cache: dict[str, Any] = {}
        self.ranked_opportunities: list[dict[str, Any]] = []
        self.group_states: dict[str, ScanGroupState] = {
            g: ScanGroupState(
                group=g,
                provider=p,
            )
            for g, p in (
                ("CRYPTO_SPOT", "binance_spot_public"),
                ("CRYPTO_FUTURES", "binance_futures_public"),
                ("FOREX_BIQUOTE", "biquote_market_data"),
                ("MT5_BROKER", "mt5_broker_terminal"),
            )
        }
        self._ws_task: asyncio.Task[None] | None = None
        self._ws_prices: dict[str, dict[str, Any]] = {}
        self._ws_last_msg_utc: str | None = None
        self._ws_status: str = "IDLE"
        self._running = False
        self._scan_lock = asyncio.Lock()
        self._db_initialized = False

    def initialize_db(self) -> None:
        if self.sqlite is None or self._db_initialized:
            return
        try:
            conn = self.sqlite._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS mm_provider_health (
                        provider_id TEXT PRIMARY KEY,
                        status TEXT NOT NULL,
                        latency_ms REAL,
                        rate_limit_remaining INTEGER,
                        used_weight_1m INTEGER,
                        discovered_symbols_count INTEGER,
                        websocket_status TEXT,
                        last_error TEXT,
                        payload_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS mm_instruments (
                        provider_id TEXT NOT NULL,
                        original_symbol TEXT NOT NULL,
                        market TEXT NOT NULL,
                        normalized_symbol TEXT NOT NULL,
                        status TEXT,
                        metadata_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL,
                        PRIMARY KEY (provider_id, original_symbol)
                    );
                    CREATE INDEX IF NOT EXISTS idx_mm_instruments_market ON mm_instruments(market);
                    CREATE TABLE IF NOT EXISTS mm_scan_cycles (
                        scan_id TEXT PRIMARY KEY,
                        market_group TEXT NOT NULL,
                        provider_id TEXT NOT NULL,
                        total_available INTEGER,
                        total_scanned INTEGER,
                        succeeded INTEGER,
                        skipped INTEGER,
                        failed INTEGER,
                        stale INTEGER,
                        duration_ms REAL,
                        opportunity_count INTEGER,
                        error TEXT,
                        started_at_utc TEXT NOT NULL,
                        completed_at_utc TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS mm_scan_results (
                        market_group TEXT NOT NULL,
                        original_symbol TEXT NOT NULL,
                        provider_id TEXT NOT NULL,
                        market TEXT NOT NULL,
                        last_price REAL,
                        change_24h_pct REAL,
                        freshness_seconds REAL,
                        market_state TEXT,
                        data_quality TEXT,
                        payload_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL,
                        PRIMARY KEY (market_group, original_symbol)
                    );
                    CREATE TABLE IF NOT EXISTS mm_analysis_snapshots (
                        cache_key TEXT PRIMARY KEY,
                        market TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        decision TEXT NOT NULL,
                        regime TEXT,
                        payload_json TEXT NOT NULL,
                        analyzed_at_utc TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS mm_opportunities (
                        opp_id TEXT PRIMARY KEY,
                        market TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        provider_id TEXT NOT NULL,
                        direction TEXT NOT NULL,
                        rank_score REAL NOT NULL,
                        execution_eligible INTEGER NOT NULL DEFAULT 0,
                        payload_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_mm_opp_score ON mm_opportunities(rank_score DESC);
                    """
                )
            finally:
                conn.close()
            self._db_initialized = True
        except Exception as exc:
            logger.warning("MultiMarket SQLite init warning: {}", exc)

    def _persist_provider_health(self) -> None:
        if self.sqlite is None:
            return
        self.initialize_db()
        now = datetime.now(UTC).isoformat()
        try:
            with self.sqlite.transaction() as conn:
                for src in self.di._all_sources():
                    conn.execute(
                        """
                        INSERT INTO mm_provider_health (
                            provider_id, status, latency_ms, rate_limit_remaining,
                            used_weight_1m, discovered_symbols_count, websocket_status,
                            last_error, payload_json, updated_at_utc
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(provider_id) DO UPDATE SET
                            status=excluded.status,
                            latency_ms=excluded.latency_ms,
                            rate_limit_remaining=excluded.rate_limit_remaining,
                            used_weight_1m=excluded.used_weight_1m,
                            discovered_symbols_count=excluded.discovered_symbols_count,
                            websocket_status=excluded.websocket_status,
                            last_error=excluded.last_error,
                            payload_json=excluded.payload_json,
                            updated_at_utc=excluded.updated_at_utc;
                        """,
                        (
                            src.id,
                            src.status.value,
                            src.avg_latency_ms,
                            src.rate_limit_remaining,
                            src.used_weight_1m,
                            src.discovered_symbols_count,
                            src.websocket_status,
                            src.last_error,
                            json.dumps(src.model_dump(mode="json"), default=str),
                            now,
                        ),
                    )
        except Exception as exc:
            logger.debug("mm_provider_health persist skipped: {}", exc)

    def _persist_instruments(self, rows: list[dict[str, Any]]) -> None:
        if self.sqlite is None or not rows:
            return
        self.initialize_db()
        now = datetime.now(UTC).isoformat()
        try:
            with self.sqlite.transaction() as conn:
                conn.executemany(
                    """
                    INSERT INTO mm_instruments (
                        provider_id, original_symbol, market, normalized_symbol,
                        status, metadata_json, updated_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(provider_id, original_symbol) DO UPDATE SET
                        market=excluded.market,
                        normalized_symbol=excluded.normalized_symbol,
                        status=excluded.status,
                        metadata_json=excluded.metadata_json,
                        updated_at_utc=excluded.updated_at_utc;
                    """,
                    [
                        (
                            r.get("provider_id", ""),
                            r.get("original_symbol", ""),
                            r.get("market", ""),
                            r.get("normalized_symbol", ""),
                            r.get("status", ""),
                            json.dumps(r, default=str),
                            now,
                        )
                        for r in rows
                    ],
                )
        except Exception as exc:
            logger.debug("mm_instruments persist skipped: {}", exc)

    def _persist_scan_cycle(self, st: ScanGroupState, records: list[UnifiedMarketRecord]) -> None:
        if self.sqlite is None:
            return
        self.initialize_db()
        now = datetime.now(UTC).isoformat()
        try:
            with self.sqlite.transaction() as conn:
                if st.scan_id:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO mm_scan_cycles (
                            scan_id, market_group, provider_id, total_available, total_scanned,
                            succeeded, skipped, failed, stale, duration_ms, opportunity_count,
                            error, started_at_utc, completed_at_utc
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            st.scan_id,
                            st.group,
                            st.provider,
                            st.total_available,
                            st.total_scanned,
                            st.succeeded,
                            st.skipped,
                            st.failed,
                            st.stale,
                            st.duration_ms,
                            st.opportunity_count,
                            st.last_error,
                            st.last_scan_start_utc or now,
                            st.last_scan_end_utc or now,
                        ),
                    )
                if records:
                    conn.executemany(
                        """
                        INSERT INTO mm_scan_results (
                            market_group, original_symbol, provider_id, market,
                            last_price, change_24h_pct, freshness_seconds, market_state,
                            data_quality, payload_json, updated_at_utc
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(market_group, original_symbol) DO UPDATE SET
                            last_price=excluded.last_price,
                            change_24h_pct=excluded.change_24h_pct,
                            freshness_seconds=excluded.freshness_seconds,
                            market_state=excluded.market_state,
                            data_quality=excluded.data_quality,
                            payload_json=excluded.payload_json,
                            updated_at_utc=excluded.updated_at_utc;
                        """,
                        [
                            (
                                st.group,
                                r.original_symbol,
                                r.provider,
                                r.market,
                                r.last_price if r.last_price is not None else r.mid,
                                r.change_24h_pct,
                                r.freshness_seconds,
                                r.market_state,
                                r.data_quality,
                                json.dumps(r.model_dump(mode="json"), default=str),
                                now,
                            )
                            for r in records[:400]
                        ],
                    )
        except Exception as exc:
            logger.debug("mm_scan persist skipped: {}", exc)

    def _persist_analysis(self, key: str, result: dict[str, Any]) -> None:
        if self.sqlite is None:
            return
        self.initialize_db()
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO mm_analysis_snapshots (
                        cache_key, market, symbol, decision, regime, payload_json, analyzed_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        decision=excluded.decision,
                        regime=excluded.regime,
                        payload_json=excluded.payload_json,
                        analyzed_at_utc=excluded.analyzed_at_utc;
                    """,
                    (
                        key,
                        str(result.get("market", "")),
                        str(result.get("symbol", "")),
                        str(result.get("decision", "WAIT")),
                        str(result.get("regime", "UNCERTAIN")),
                        json.dumps(result, default=str),
                        datetime.now(UTC).isoformat(),
                    ),
                )
        except Exception as exc:
            logger.debug("mm_analysis persist skipped: {}", exc)

    def _persist_opportunities(self, opps: list[dict[str, Any]]) -> None:
        if self.sqlite is None or not opps:
            return
        self.initialize_db()
        now = datetime.now(UTC).isoformat()
        try:
            with self.sqlite.transaction() as conn:
                conn.executemany(
                    """
                    INSERT INTO mm_opportunities (
                        opp_id, market, symbol, provider_id, direction,
                        rank_score, execution_eligible, payload_json, updated_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(opp_id) DO UPDATE SET
                        market=excluded.market,
                        symbol=excluded.symbol,
                        provider_id=excluded.provider_id,
                        direction=excluded.direction,
                        rank_score=excluded.rank_score,
                        execution_eligible=excluded.execution_eligible,
                        payload_json=excluded.payload_json,
                        updated_at_utc=excluded.updated_at_utc;
                    """,
                    [
                        (
                            str(o.get("opp_id") or f"opp-{uuid.uuid4().hex[:8]}"),
                            str(o.get("market", "")),
                            str(o.get("symbol", "")),
                            str(o.get("provider", "")),
                            str(o.get("direction", "WAIT")),
                            float(o.get("rank_score", 0.0)),
                            1 if o.get("execution_eligible") else 0,
                            json.dumps(o, default=str),
                            now,
                        )
                        for o in opps
                    ],
                )
        except Exception as exc:
            logger.debug("mm_opportunities persist skipped: {}", exc)

    # ------------------------------------------------------------------
    # Lifecycle & Binance Spot WebSocket Streamer (with REST Fallback)
    # ------------------------------------------------------------------

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self.initialize_db()
        self._ws_task = asyncio.create_task(
            self._binance_spot_ws_loop(), name="binance_spot_miniticker_ws"
        )
        asyncio.create_task(self.run_full_refresh(), name="mm_initial_refresh")

    async def shutdown(self) -> None:
        self._running = False
        if self._ws_task is not None:
            self._ws_task.cancel()
            try:
                await self._ws_task
            except asyncio.CancelledError:
                pass
            self._ws_task = None

    async def _binance_spot_ws_loop(self) -> None:
        """Continuous live stream via Binance Spot public WebSocket (`data-stream.binance.vision`)."""
        url = "wss://data-stream.binance.vision/ws/!miniTicker@arr"
        backoff = 3.0
        while self._running:
            try:
                self._ws_status = "CONNECTING"
                self.binance_spot.source.websocket_status = "CONNECTING"
                async with websockets.connect(url, open_timeout=10, ping_interval=20) as ws:
                    self._ws_status = "CONNECTED"
                    self.binance_spot.source.websocket_status = "CONNECTED"
                    backoff = 3.0
                    async for raw in ws:
                        if not self._running:
                            break
                        items = json.loads(raw)
                        now_iso = datetime.now(UTC).isoformat()
                        self._ws_last_msg_utc = now_iso
                        if isinstance(items, list):
                            for it in items:
                                sym = it.get("s")
                                if sym:
                                    self._ws_prices[sym] = {
                                        "close": float(it.get("c") or 0.0),
                                        "open": float(it.get("o") or 0.0),
                                        "high": float(it.get("h") or 0.0),
                                        "low": float(it.get("l") or 0.0),
                                        "volume": float(it.get("v") or 0.0),
                                        "quote_volume": float(it.get("q") or 0.0),
                                        "event_time_ms": int(it.get("E") or 0),
                                    }
            except asyncio.CancelledError:
                self._ws_status = "STOPPED"
                self.binance_spot.source.websocket_status = "STOPPED"
                raise
            except Exception as exc:
                self._ws_status = "REST_FALLBACK"
                self.binance_spot.source.websocket_status = f"REST_FALLBACK ({type(exc).__name__})"
                await asyncio.sleep(min(backoff, 60.0))
                backoff = min(backoff * 1.5, 60.0)

    # ------------------------------------------------------------------
    # Dynamic Discovery & Group Scanning
    # ------------------------------------------------------------------

    async def discover_all_instruments(self) -> dict[str, int]:
        """Dynamically discover all supported Crypto Spot, Crypto Futures & biquote instruments."""
        counts: dict[str, int] = {}
        async with httpx.AsyncClient(
            timeout=15.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        ) as client:
            spot, fut, bq = await asyncio.gather(
                self.binance_spot.discover_symbols(client),
                self.binance_futures.discover_symbols(client),
                self.biquote.discover_symbols(client, quoted_within_days=7),
                return_exceptions=True,
            )
        for key, res in (("CRYPTO_SPOT", spot), ("CRYPTO_FUTURES", fut), ("FOREX_BIQUOTE", bq)):
            if isinstance(res, list) and res:
                self.instruments[key] = res
                self._persist_instruments(res)
                counts[key] = len(res)
            else:
                counts[key] = len(self.instruments.get(key, []))
        mt5_cnt = 0
        if self.di.scanner is not None:
            mt5_cnt = int(self.di.scanner.get_overview().total_discovered or 0)
        counts["MT5_BROKER"] = mt5_cnt
        return counts

    async def scan_crypto_spot(self, max_batch: int = 80) -> ScanGroupState:
        st = self.group_states["CRYPTO_SPOT"]
        st.scan_id = f"mm-spot-{uuid.uuid4().hex[:8]}"
        t0 = time.perf_counter()
        st.last_scan_start_utc = datetime.now(UTC).isoformat()
        st.currently_scanning = None
        st.total_scanned = 0
        st.succeeded = 0
        st.stale = 0
        st.skipped = 0
        st.failed = 0
        st.last_error = None
        records: list[UnifiedMarketRecord] = []
        try:
            async with httpx.AsyncClient(
                timeout=15.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
            ) as client:
                if not self.instruments["CRYPTO_SPOT"]:
                    self.instruments["CRYPTO_SPOT"] = await self.binance_spot.discover_symbols(client)
                    self._persist_instruments(self.instruments["CRYPTO_SPOT"])
                tickers = await self.binance_spot.fetch_24hr_tickers(client)
            st.total_available = len(self.instruments["CRYPTO_SPOT"])
            by_sym = {t["symbol"]: t for t in tickers if isinstance(t, dict) and "symbol" in t}
            now = datetime.now(UTC)

            # Prioritize core liquid pairs + top USDT pairs by 24h quote volume
            usdt_syms = [
                r["original_symbol"]
                for r in self.instruments["CRYPTO_SPOT"]
                if r.get("quote_asset") == "USDT" and r["original_symbol"] in by_sym
            ]
            usdt_syms.sort(
                key=lambda s: float(by_sym[s].get("quoteVolume") or 0.0), reverse=True
            )
            chosen: list[str] = []
            for s in list(CORE_CRYPTO_WATCH) + usdt_syms:
                if s in by_sym and s not in chosen:
                    chosen.append(s)
                if len(chosen) >= max_batch:
                    break

            for sym in chosen:
                st.currently_scanning = sym
                t = by_sym[sym]
                bid = float(t.get("bidPrice") or 0.0) or None
                ask = float(t.get("askPrice") or 0.0) or None
                mid = ((bid + ask) / 2.0) if (bid and ask) else None
                last_px = float(t.get("lastPrice") or 0.0) or mid
                c_ms = int(t.get("closeTime") or 0)
                ev_ts = datetime.fromtimestamp(c_ms / 1000.0, tz=UTC) if c_ms > 0 else now
                age = max(0.0, (now - ev_ts).total_seconds())
                rec = UnifiedMarketRecord(
                    provider="binance_spot_public",
                    market="CRYPTO_SPOT",
                    instrument=sym,
                    original_symbol=sym,
                    normalized_symbol=sym,
                    data_type="STATS",
                    bid=bid,
                    ask=ask,
                    mid=mid,
                    last_price=last_px,
                    spread=round(ask - bid, 8) if (bid and ask) else None,
                    change_24h_pct=float(t.get("priceChangePercent") or 0.0),
                    volume=float(t.get("volume") or 0.0),
                    volume_type="EXCHANGE_BASE",
                    timestamp_utc=ev_ts,
                    original_timestamp=str(c_ms),
                    source_status="HEALTHY",
                    freshness_seconds=round(age, 1),
                    market_state="OPEN",
                    data_quality="STALE" if age > 180.0 else "VALID",
                    metadata={
                        "quote_volume_24h": float(t.get("quoteVolume") or 0.0),
                        "trade_count_24h": int(t.get("count") or 0),
                        "high_24h": float(t.get("highPrice") or 0.0),
                        "low_24h": float(t.get("lowPrice") or 0.0),
                        "weighted_avg_price": float(t.get("weightedAvgPrice") or 0.0),
                        "ws_streaming": sym in self._ws_prices,
                    },
                )
                self.snapshots["CRYPTO_SPOT"][sym] = rec
                records.append(rec)

            st.currently_scanning = None
            st.total_scanned = len(records)
            st.succeeded = sum(1 for r in records if r.data_quality == "VALID")
            st.stale = sum(1 for r in records if r.data_quality == "STALE")
            st.skipped = max(0, st.total_available - st.total_scanned)
            st.failed = 0
            st.last_error = None
        except Exception as exc:
            records = []
            st.currently_scanning = None
            st.total_scanned = 0
            st.succeeded = 0
            st.stale = 0
            st.skipped = max(0, st.total_available)
            st.failed = 1
            st.last_error = f"{type(exc).__name__}: {exc}"
            logger.warning("CRYPTO_SPOT scan warning: {}", exc)

        st.duration_ms = round((time.perf_counter() - t0) * 1000, 1)
        st.last_scan_end_utc = datetime.now(UTC).isoformat()
        st.next_scan_utc = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
        self._persist_scan_cycle(st, records)
        return st

    async def scan_crypto_futures(self, max_batch: int = 80) -> ScanGroupState:
        st = self.group_states["CRYPTO_FUTURES"]
        st.scan_id = f"mm-fut-{uuid.uuid4().hex[:8]}"
        t0 = time.perf_counter()
        st.last_scan_start_utc = datetime.now(UTC).isoformat()
        st.currently_scanning = None
        st.total_scanned = 0
        st.succeeded = 0
        st.stale = 0
        st.skipped = 0
        st.failed = 0
        st.last_error = None
        records: list[UnifiedMarketRecord] = []
        try:
            async with httpx.AsyncClient(
                timeout=15.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
            ) as client:
                if not self.instruments["CRYPTO_FUTURES"]:
                    self.instruments["CRYPTO_FUTURES"] = await self.binance_futures.discover_symbols(client)
                    self._persist_instruments(self.instruments["CRYPTO_FUTURES"])
                tickers, premiums = await asyncio.gather(
                    self.binance_futures.fetch_24hr_tickers(client),
                    self.binance_futures.fetch_premium_index(client),
                )
            st.total_available = len(self.instruments["CRYPTO_FUTURES"])
            by_t = {t["symbol"]: t for t in tickers if isinstance(t, dict) and "symbol" in t}
            by_p = {p["symbol"]: p for p in premiums if isinstance(p, dict) and "symbol" in p}
            now = datetime.now(UTC)

            usdt_syms = [
                r["original_symbol"]
                for r in self.instruments["CRYPTO_FUTURES"]
                if r.get("quote_asset") == "USDT"
                and r.get("contract_type") == "PERPETUAL"
                and r["original_symbol"] in by_t
            ]
            usdt_syms.sort(
                key=lambda s: float(by_t[s].get("quoteVolume") or 0.0), reverse=True
            )
            chosen: list[str] = []
            for s in list(CORE_CRYPTO_WATCH) + usdt_syms:
                if s in by_t and s not in chosen:
                    chosen.append(s)
                if len(chosen) >= max_batch:
                    break

            for sym in chosen:
                st.currently_scanning = sym
                t = by_t[sym]
                p = by_p.get(sym, {})
                last_px = float(t.get("lastPrice") or 0.0) or None
                mark_px = float(p.get("markPrice") or 0.0) or None
                idx_px = float(p.get("indexPrice") or 0.0) or None
                fund_rate = float(p.get("lastFundingRate")) if p.get("lastFundingRate") not in (None, "") else None
                c_ms = int(t.get("closeTime") or 0)
                ev_ts = datetime.fromtimestamp(c_ms / 1000.0, tz=UTC) if c_ms > 0 else now
                age = max(0.0, (now - ev_ts).total_seconds())
                rec = UnifiedMarketRecord(
                    provider="binance_futures_public",
                    market="CRYPTO_FUTURES",
                    instrument=sym,
                    original_symbol=sym,
                    normalized_symbol=sym,
                    data_type="DERIVATIVES",
                    last_price=last_px,
                    mid=mark_px,
                    change_24h_pct=float(t.get("priceChangePercent") or 0.0),
                    volume=float(t.get("volume") or 0.0),
                    volume_type="EXCHANGE_FUTURES_CONTRACTS",
                    timestamp_utc=ev_ts,
                    original_timestamp=str(c_ms),
                    source_status="HEALTHY",
                    freshness_seconds=round(age, 1),
                    market_state="OPEN",
                    data_quality="STALE" if age > 180.0 else "VALID",
                    metadata={
                        "mark_price": mark_px,
                        "index_price": idx_px,
                        "last_funding_rate": fund_rate,
                        "annualized_funding_pct": round(fund_rate * 3 * 365 * 100.0, 2) if fund_rate is not None else None,
                        "next_funding_time_ms": p.get("nextFundingTime"),
                        "quote_volume_24h": float(t.get("quoteVolume") or 0.0),
                        "trade_count_24h": int(t.get("count") or 0),
                        "high_24h": float(t.get("highPrice") or 0.0),
                        "low_24h": float(t.get("lowPrice") or 0.0),
                    },
                )
                self.snapshots["CRYPTO_FUTURES"][sym] = rec
                records.append(rec)

            st.currently_scanning = None
            st.total_scanned = len(records)
            st.succeeded = sum(1 for r in records if r.data_quality == "VALID")
            st.stale = sum(1 for r in records if r.data_quality == "STALE")
            st.skipped = max(0, st.total_available - st.total_scanned)
            st.failed = 0
            st.last_error = None
        except Exception as exc:
            records = []
            st.currently_scanning = None
            st.total_scanned = 0
            st.succeeded = 0
            st.stale = 0
            st.skipped = max(0, st.total_available)
            st.failed = 1
            st.last_error = f"{type(exc).__name__}: {exc}"
            logger.warning("CRYPTO_FUTURES scan warning: {}", exc)

        st.duration_ms = round((time.perf_counter() - t0) * 1000, 1)
        st.last_scan_end_utc = datetime.now(UTC).isoformat()
        st.next_scan_utc = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
        self._persist_scan_cycle(st, records)
        return st

    async def scan_forex_biquote(self, max_batch: int = 100) -> ScanGroupState:
        st = self.group_states["FOREX_BIQUOTE"]
        st.scan_id = f"mm-fx-{uuid.uuid4().hex[:8]}"
        t0 = time.perf_counter()
        st.last_scan_start_utc = datetime.now(UTC).isoformat()
        st.currently_scanning = None
        st.total_scanned = 0
        st.succeeded = 0
        st.stale = 0
        st.skipped = 0
        st.failed = 0
        st.last_error = None
        records: list[UnifiedMarketRecord] = []
        try:
            async with httpx.AsyncClient(
                timeout=15.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
            ) as client:
                if not self.instruments["FOREX_BIQUOTE"]:
                    self.instruments["FOREX_BIQUOTE"] = await self.biquote.discover_symbols(
                        client, quoted_within_days=7
                    )
                    self._persist_instruments(self.instruments["FOREX_BIQUOTE"])
                avail = self.instruments["FOREX_BIQUOTE"]
                st.total_available = len(avail)
                fx_first = [
                    r["original_symbol"]
                    for r in avail
                    if r.get("market") in ("FOREX", "METALS", "INDICES")
                ]
                chosen: list[str] = []
                for s in list(FX_STRENGTH_PAIRS) + ["XAUUSD", "XAGUSD"] + fx_first:
                    if s and s not in chosen:
                        chosen.append(s)
                    if len(chosen) >= max_batch:
                        break
                batch = await self.biquote.fetch_batch_quotes(client, chosen)
            cat_map = {r["original_symbol"].upper(): r.get("market", "FOREX") for r in self.instruments["FOREX_BIQUOTE"]}
            for sym, norm_rec in batch.items():
                pl = norm_rec.payload
                mkt = cat_map.get(sym, "FOREX")
                rec = UnifiedMarketRecord(
                    provider="biquote_market_data",
                    market=mkt,
                    instrument=sym,
                    original_symbol=norm_rec.original_symbol,
                    normalized_symbol=sym,
                    data_type="QUOTE",
                    bid=pl.get("bid"),
                    ask=pl.get("ask"),
                    mid=pl.get("mid"),
                    last_price=None,  # PDF rule: last is always 0 for FX/CFD -> use mid
                    spread=pl.get("spread"),
                    change_24h_pct=pl.get("day_diff_pct"),
                    volume=None,  # PDF rule: real FX volume is 0 / unavailable
                    volume_type="UNAVAILABLE",
                    timestamp_utc=norm_rec.event_timestamp_utc,
                    original_timestamp=pl.get("original_timestamp"),
                    source_status="HEALTHY",
                    freshness_seconds=pl.get("freshness_seconds"),
                    market_state=str(pl.get("market_state") or "UNKNOWN"),
                    data_quality=norm_rec.quality_status,
                    metadata={
                        "upstream_source": pl.get("upstream_source"),
                        "exchange": pl.get("exchange"),
                        "high_day": pl.get("high"),
                        "low_day": pl.get("low"),
                    },
                )
                self.snapshots["FOREX_BIQUOTE"][sym] = rec
                records.append(rec)

            st.currently_scanning = None
            st.total_scanned = len(records)
            st.succeeded = sum(1 for r in records if r.data_quality == "VALID")
            st.stale = sum(1 for r in records if r.data_quality == "STALE")
            st.skipped = max(0, st.total_available - st.total_scanned)
            st.failed = max(0, len(chosen) - len(records))
            st.last_error = None
        except Exception as exc:
            records = []
            st.currently_scanning = None
            st.total_scanned = 0
            st.succeeded = 0
            st.stale = 0
            st.skipped = max(0, st.total_available)
            st.failed = 1
            st.last_error = f"{type(exc).__name__}: {exc}"
            logger.warning("FOREX_BIQUOTE scan warning: {}", exc)

        st.duration_ms = round((time.perf_counter() - t0) * 1000, 1)
        st.last_scan_end_utc = datetime.now(UTC).isoformat()
        st.next_scan_utc = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
        self._persist_scan_cycle(st, records)
        return st

    def _sync_mt5_group_state(self) -> None:
        if self.di.scanner is None:
            return
        ov = self.di.scanner.get_overview()
        st = self.group_states["MT5_BROKER"]
        mt5_only_disc = len(self.di.scanner.registry.all_symbols()) if hasattr(self.di.scanner, "registry") else ov.total_discovered
        st.scan_id = ov.last_scan_id
        st.total_available = mt5_only_disc
        st.total_scanned = ov.batch_size or ov.total_scanned
        st.succeeded = ov.data_ok_count
        st.failed = ov.data_failed_count
        st.stale = ov.stale_count
        st.skipped = max(0, mt5_only_disc - st.total_scanned)
        st.duration_ms = ov.latest_scan_duration_ms
        st.last_scan_end_utc = ov.timestamp_utc.isoformat()

    # ------------------------------------------------------------------
    # Crypto-Specific & Forex-Specific Intelligence
    # ------------------------------------------------------------------

    async def analyze_crypto_intel(self, symbol: str = "BTCUSDT") -> dict[str, Any]:
        """Dedicated Crypto Spot + USD-M Futures intelligence (never mixes Spot & Futures prices)."""
        pair = BinancePublicConnector._pair(symbol)
        async with httpx.AsyncClient(
            timeout=12.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        ) as client:
            spot_q, fut_q, prem, oi, funding_hist, lsr, spot_ob, trades, spot_kl = await asyncio.gather(
                self.binance_spot.fetch_quote(client, pair),
                self.binance_futures.fetch_quote(client, pair),
                self.binance_futures.fetch_premium_index(client, pair),
                self.binance_futures.fetch_open_interest(client, pair),
                self.binance_futures.fetch_funding_history(client, pair, limit=8),
                self.binance_futures.fetch_long_short_ratio(client, pair, period="1h", limit=6),
                self.binance_spot.fetch_orderbook(client, pair, limit=20),
                self.binance_spot.fetch_recent_trades(client, pair, limit=100),
                self.binance_spot.fetch_candles(client, pair, timeframe="1h", limit=60),
                return_exceptions=True,
            )

        spot_mid = None
        if hasattr(spot_q, "payload"):
            spot_mid = (spot_q.payload["bid"] + spot_q.payload["ask"]) / 2.0
        fut_mid = None
        if hasattr(fut_q, "payload"):
            fut_mid = (fut_q.payload["bid"] + fut_q.payload["ask"]) / 2.0

        basis_pct = None
        if spot_mid and fut_mid and spot_mid > 0:
            basis_pct = round(((fut_mid - spot_mid) / spot_mid) * 100.0, 4)

        p0 = prem[0] if isinstance(prem, list) and prem else {}
        mark_px = float(p0.get("markPrice")) if p0.get("markPrice") else None
        index_px = float(p0.get("indexPrice")) if p0.get("indexPrice") else None
        fund_rate = float(p0.get("lastFundingRate")) if p0.get("lastFundingRate") not in (None, "") else None
        annualized_funding = round(fund_rate * 3 * 365 * 100.0, 2) if fund_rate is not None else None

        oi_val = float(oi.get("openInterest")) if isinstance(oi, dict) and oi.get("openInterest") else None
        lsr_latest = lsr[-1] if isinstance(lsr, list) and lsr else None

        # Order-book imbalance (real L2 depth)
        ob_imbalance = None
        bid_depth_val = None
        ask_depth_val = None
        if hasattr(spot_ob, "payload"):
            bids = spot_ob.payload.get("bids", [])
            asks = spot_ob.payload.get("asks", [])
            bid_depth_val = round(sum(q for _, q in bids), 4)
            ask_depth_val = round(sum(q for _, q in asks), 4)
            if (bid_depth_val + ask_depth_val) > 0:
                ob_imbalance = round((bid_depth_val - ask_depth_val) / (bid_depth_val + ask_depth_val), 4)

        # Recent trade taker aggressor imbalance (isBuyerMaker=False => aggressive BUY)
        buy_vol = 0.0
        sell_vol = 0.0
        if isinstance(trades, list):
            for tr in trades:
                q = float(tr.get("qty") or 0.0)
                if tr.get("isBuyerMaker"):
                    sell_vol += q
                else:
                    buy_vol += q
        trade_imbalance = round((buy_vol - sell_vol) / (buy_vol + sell_vol), 4) if (buy_vol + sell_vol) > 0 else None

        # Spot H1 technicals & volume spike
        bars_h1 = []
        if isinstance(spot_kl, list):
            for r in spot_kl:
                p = r.payload
                bars_h1.append({"open": p["open"], "high": p["high"], "low": p["low"], "close": p["close"], "volume": p["volume"]})
        h1_ta = analyze_ohlcv_bars(bars_h1, timeframe="H1", volume_type="EXCHANGE_BASE")

        # Event/anomaly detections strictly from real measured values
        signals: list[str] = []
        if fund_rate is not None and abs(fund_rate) >= 0.0005:
            signals.append(f"FUNDING_RATE_EXTREME ({fund_rate*100:.4f}% / 8h)")
        if basis_pct is not None and abs(basis_pct) >= 0.25:
            signals.append(f"FUTURES_SPOT_DIVERGENCE ({basis_pct:+.3f}%)")
        if h1_ta.get("volume_spike_ratio") and h1_ta["volume_spike_ratio"] >= 1.8:
            signals.append(f"UNUSUAL_VOLUME_SPIKE ({h1_ta['volume_spike_ratio']}x 20-bar avg)")
        if h1_ta.get("volatility_state") == "EXPANSION":
            signals.append("VOLATILITY_EXPANSION")
        for e in h1_ta.get("smc_events", []):
            if "BOS_" in e or "SWEEP" in e:
                signals.append(e)

        result = {
            "symbol": pair,
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "spot": {
                "provider": "binance_spot_public",
                "mid_price": round(spot_mid, 8) if spot_mid else None,
                "volume_type": "EXCHANGE_BASE",
                "orderbook_bid_qty_top20": bid_depth_val,
                "orderbook_ask_qty_top20": ask_depth_val,
                "orderbook_imbalance": ob_imbalance,
                "recent_trades_buy_qty": round(buy_vol, 4),
                "recent_trades_sell_qty": round(sell_vol, 4),
                "trade_aggressor_imbalance": trade_imbalance,
                "h1_analysis": h1_ta,
            },
            "futures": {
                "provider": "binance_futures_public",
                "mid_price": round(fut_mid, 8) if fut_mid else None,
                "mark_price": mark_px,
                "index_price": index_px,
                "basis_pct_vs_spot": basis_pct,
                "last_funding_rate": fund_rate,
                "annualized_funding_pct": annualized_funding,
                "next_funding_time_ms": p0.get("nextFundingTime"),
                "funding_history_count": len(funding_hist) if isinstance(funding_hist, list) else 0,
                "open_interest": oi_val,
                "long_short_account_ratio": float(lsr_latest["longShortRatio"]) if lsr_latest else None,
                "long_account_pct": round(float(lsr_latest["longAccount"]) * 100.0, 2) if lsr_latest else None,
                "short_account_pct": round(float(lsr_latest["shortAccount"]) * 100.0, 2) if lsr_latest else None,
                "account_endpoints_note": "Signed Account PDF endpoints (/fapi/v2/account etc.) require X-MBX-APIKEY (disabled).",
            },
            "detections": signals,
            "data_limitations": [
                "Liquidation stream unavailable (requires WS forceOrder subscription or external paid feed); never inferred from price.",
                "BTC dominance unavailable (no verified free live dominance endpoint in configured PDFs).",
                "Spot and Futures prices/volumes are strictly kept separate.",
            ],
        }
        self.crypto_intel_cache[pair] = result
        return result

    def compute_forex_intelligence(self) -> dict[str, Any]:
        """Forex-specific intelligence: sessions, currency strength from actual quotes, calendar exposure."""
        session = detect_fx_session()
        fx_snaps = self.snapshots.get("FOREX_BIQUOTE", {})

        # Compute Currency Strength purely from actual day_diff_pct on major pairs
        scores: dict[str, list[float]] = {c: [] for c in MAJOR_FX_CURRENCIES}
        pairs_used: list[dict[str, Any]] = []
        closed_count = 0
        for sym in FX_STRENGTH_PAIRS:
            rec = fx_snaps.get(sym)
            if rec is None or rec.change_24h_pct is None:
                continue
            if rec.market_state == "CLOSED":
                closed_count += 1
            base, quote = sym[:3], sym[3:6]
            chg = float(rec.change_24h_pct)
            if base in scores:
                scores[base].append(chg)
            if quote in scores:
                scores[quote].append(-chg)
            pairs_used.append(
                {
                    "symbol": sym,
                    "mid": rec.mid,
                    "spread": rec.spread,
                    "day_diff_pct": chg,
                    "market_state": rec.market_state,
                    "freshness_seconds": rec.freshness_seconds,
                    "provider": rec.provider,
                }
            )

        strength_table = [
            {
                "currency": c,
                "strength_score": round(sum(vals) / len(vals), 3) if vals else None,
                "pairs_sampled": len(vals),
            }
            for c, vals in scores.items()
        ]
        strength_table.sort(key=lambda x: (x["strength_score"] is not None, x["strength_score"] or -999), reverse=True)
        usd_row = next((r for r in strength_table if r["currency"] == "USD"), None)
        usd_score = usd_row["strength_score"] if usd_row else None
        usd_label = (
            "UNAVAILABLE"
            if usd_score is None
            else "STRONG_USD"
            if usd_score > 0.15
            else "WEAK_USD"
            if usd_score < -0.15
            else "NEUTRAL_USD"
        )

        # Upcoming economic calendar events from M10
        upcoming_events: list[dict[str, Any]] = []
        if self.news_macro is not None:
            now = datetime.now(UTC)
            evs = self.news_macro.calendar.list_events(
                start_utc=now - timedelta(hours=6),
                end_utc=now + timedelta(days=7),
                now_utc=now,
            )
            upcoming_events = [
                {
                    "event_id": e.event_id,
                    "event_name": e.event_name,
                    "country": e.country,
                    "currency": e.currency,
                    "impact_level": e.impact_level.value,
                    "scheduled_at_utc": e.scheduled_at_utc.isoformat(),
                    "actual_value": e.actual_value,
                    "forecast_value": e.forecast_value,
                    "previous_value": e.previous_value,
                    "revised_previous_value": e.revised_previous_value,
                    "time_mode": e.time_mode,
                    "source": e.source,
                }
                for e in evs[:40]
            ]

        res = {
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "session": session,
            "data_mode": "CLOSED_SESSION_LAST_CHANGE" if (pairs_used and closed_count == len(pairs_used)) else "LIVE_OR_MIXED",
            "usd_strength": {"score": usd_score, "label": usd_label},
            "currency_strength": strength_table,
            "pairs_sampled": pairs_used,
            "upcoming_calendar_events_count": len(upcoming_events),
            "upcoming_calendar_events": upcoming_events,
            "limitations": [
                "Central bank policy interest-rate table is not included in biquote free quotes; monitor via M10 Economic Calendar.",
                "FX real traded volume is unavailable (always 0 on OTC FX feeds); tickVolume used for candle activity.",
                "When session is WEEKEND_CLOSED, day_diff_pct reflects Friday's closing session, not live trading.",
            ],
        }
        self.forex_overview_cache = res
        return res

    # ------------------------------------------------------------------
    # Multi-Timeframe Analysis + Safe Strategy Scope + Explanation
    # ------------------------------------------------------------------

    async def analyze_symbol_mtf(
        self,
        symbol: str,
        market: str = "AUTO",
        timeframes: tuple[str, ...] = ("M15", "H1", "H4", "D1"),
    ) -> dict[str, Any]:
        sym = symbol.upper().replace("/", "").replace("-", "")
        if market == "AUTO":
            if sym.endswith(("USDT", "USDC", "FDUSD")) or sym in ("BTC", "ETH", "SOL", "BNB"):
                market = "CRYPTO_SPOT"
            else:
                market = "FOREX"

        tf_results: dict[str, dict[str, Any]] = {}
        provider = "binance_spot_public" if market == "CRYPTO_SPOT" else "binance_futures_public" if market == "CRYPTO_FUTURES" else "biquote_market_data"

        async with httpx.AsyncClient(
            timeout=12.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        ) as client:
            for tf in timeframes:
                if market == "CRYPTO_SPOT":
                    recs = await self.binance_spot.fetch_candles(client, sym, TF_TO_BINANCE.get(tf, "1h"), limit=210)
                    v_type = "EXCHANGE_BASE"
                elif market == "CRYPTO_FUTURES":
                    recs = await self.binance_futures.fetch_candles(client, sym, TF_TO_BINANCE.get(tf, "1h"), limit=210)
                    v_type = "EXCHANGE_FUTURES_CONTRACTS"
                else:
                    recs = await self.biquote.fetch_candles(client, sym, tf, limit=210)
                    v_type = "TICK_VOLUME"
                bars = [
                    {
                        "open": r.payload["open"],
                        "high": r.payload["high"],
                        "low": r.payload["low"],
                        "close": r.payload["close"],
                        "volume": r.payload.get("volume", 0.0),
                    }
                    for r in recs
                ]
                tf_results[tf] = analyze_ohlcv_bars(bars, timeframe=tf, volume_type=v_type)

        avail = [v for v in tf_results.values() if v.get("available")]
        bulls = sum(1 for v in avail if v.get("direction") == "BULLISH")
        bears = sum(1 for v in avail if v.get("direction") == "BEARISH")
        neutrals = sum(1 for v in avail if v.get("direction") == "NEUTRAL")

        if not avail:
            alignment = "INSUFFICIENT_DATA"
            decision = "INSUFFICIENT_DATA"
            explanation = f"Insufficient OHLCV history from {provider} for {sym}."
        elif bulls >= max(2, len(avail) - 1) and bears == 0:
            alignment = "BULLISH_ALIGNED"
            decision = "BUY"
            explanation = f"{bulls}/{len(avail)} timeframes show bullish confluence (EMA + MACD + RSI + structure)."
        elif bears >= max(2, len(avail) - 1) and bulls == 0:
            alignment = "BEARISH_ALIGNED"
            decision = "SELL"
            explanation = f"{bears}/{len(avail)} timeframes show bearish confluence (EMA + MACD + RSI + structure)."
        else:
            alignment = "CONFLICTING_OR_NEUTRAL"
            decision = "WAIT"
            explanation = f"Timeframes conflict or lack confluence ({bulls} bullish, {bears} bearish, {neutrals} neutral)."

        # Event risk check for Forex/Metals
        event_risk: list[str] = []
        if self.news_macro is not None and market in ("FOREX", "METALS", "MT5_BROKER"):
            now = datetime.now(UTC)
            evs = self.news_macro.calendar.list_events(start_utc=now, end_utc=now + timedelta(hours=24), now_utc=now)
            for e in evs:
                if e.impact_level.value == "HIGH" and e.currency and e.currency in sym:
                    event_risk.append(f"HIGH {e.currency}: {e.event_name} @ {e.scheduled_at_utc.isoformat()}")

        primary = tf_results.get("H1") or (avail[0] if avail else {})
        entry_ref = primary.get("close")
        atr_ref = primary.get("atr14")
        sl_ref = tp_ref = rr_ref = None
        if decision in ("BUY", "SELL") and entry_ref and atr_ref and atr_ref > 0:
            if decision == "BUY":
                sl_ref = round(entry_ref - atr_ref * 1.5, 6)
                tp_ref = round(entry_ref + atr_ref * 2.5, 6)
            else:
                sl_ref = round(entry_ref + atr_ref * 1.5, 6)
                tp_ref = round(entry_ref - atr_ref * 2.5, 6)
            rr_ref = round(abs(tp_ref - entry_ref) / max(abs(entry_ref - sl_ref), 1e-9), 2)

        strategy_scope = (
            "VOL_EXPANSION_BREAKOUT (XAUUSD H1 frozen research scope — monitoring only)"
            if (sym == "XAUUSD" and "H1" in tf_results)
            else "MULTI_TIMEFRAME_CONFLUENCE_ANALYSIS (VOL_EXPANSION_BREAKOUT restricted to XAUUSD H1; suspended legacy strategies inactive)"
        )

        # Analytical confidence score (transparent heuristic — NOT calibrated win probability!)
        quality_score = round((len(avail) / max(len(timeframes), 1)) * 100.0, 1)
        out = {
            "symbol": sym,
            "market": market,
            "provider": provider,
            "analyzed_at_utc": datetime.now(UTC).isoformat(),
            "timeframes": tf_results,
            "mtf_alignment": alignment,
            "regime": primary.get("regime", "UNCERTAIN"),
            "decision": decision,
            "explanation": explanation,
            "strategy_scope": strategy_scope,
            "event_risk_flags": event_risk,
            "reference_levels_type": "NON_EXECUTABLE_ANALYTICAL_REFERENCE",
            "entry_ref": entry_ref,
            "sl_ref": sl_ref,
            "tp_ref": tp_ref,
            "rr_ref": rr_ref,
            "data_quality_score": quality_score,
            "calibrated_probability": None,  # Never fabricate calibrated probability
            "expected_net_value": None,
            "execution_eligible": False,
            "m18_validation_required": True,
        }
        if market in ("CRYPTO_SPOT", "CRYPTO_FUTURES"):
            try:
                out["crypto_intel"] = await self.analyze_crypto_intel(sym)
            except Exception:
                pass
        key = f"{market}:{sym}"
        self.analysis_cache[key] = out
        self._persist_analysis(key, out)
        return out

    # ------------------------------------------------------------------
    # Opportunity Ranking Across Markets
    # ------------------------------------------------------------------

    async def refresh_ranked_opportunities(self, sample_symbols: int = 8) -> list[dict[str, Any]]:
        """Analyze representative liquid Crypto & Forex instruments and rank transparently."""
        targets: list[tuple[str, str]] = [
            ("BTCUSDT", "CRYPTO_SPOT"),
            ("ETHUSDT", "CRYPTO_SPOT"),
            ("SOLUSDT", "CRYPTO_SPOT"),
            ("BNBUSDT", "CRYPTO_SPOT"),
            ("EURUSD", "FOREX"),
            ("GBPUSD", "FOREX"),
            ("USDJPY", "FOREX"),
            ("XAUUSD", "METALS"),
        ][:sample_symbols]

        opps: list[dict[str, Any]] = []
        for sym, mkt in targets:
            try:
                an = await self.analyze_symbol_mtf(sym, market=mkt, timeframes=("M15", "H1", "H4", "D1"))
            except Exception as exc:
                logger.debug("Opportunity analysis skipped for {}: {}", sym, exc)
                continue
            rej: list[str] = []
            if an["decision"] in ("WAIT", "INSUFFICIENT_DATA"):
                rej.append(an["explanation"])
            if mkt in ("FOREX", "METALS") and detect_fx_session()["market_closed_weekend"]:
                rej.append("Forex/Metals weekend market closed — analytical last-session prices only.")
            if an.get("event_risk_flags"):
                rej.append(f"Upcoming high-impact event risk ({len(an['event_risk_flags'])})")
            rej.append("Calibrated probability unavailable (INSUFFICIENT_DATA) — M18 execution blocked.")

            # Transparent ranking score (0-100)
            score = 0.0
            score += an["data_quality_score"] * 0.25
            if an["mtf_alignment"] in ("BULLISH_ALIGNED", "BEARISH_ALIGNED"):
                score += 30.0
            h1 = an.get("timeframes", {}).get("H1", {})
            adx = h1.get("adx14") or 0.0
            score += min(20.0, adx * 0.6)
            if h1.get("volume_spike_ratio") and h1["volume_spike_ratio"] >= 1.3:
                score += 10.0
            if an.get("rr_ref") and an["rr_ref"] >= 1.5:
                score += 10.0
            if an.get("event_risk_flags"):
                score -= 10.0
            score = round(max(0.0, min(100.0, score)), 2)

            opps.append(
                {
                    "opp_id": f"mm-{mkt.lower()}-{sym.lower()}",
                    "symbol": sym,
                    "market": mkt,
                    "provider": an["provider"],
                    "direction": an["decision"],
                    "regime": an["regime"],
                    "mtf_alignment": an["mtf_alignment"],
                    "strategy": an["strategy_scope"],
                    "timeframe": "H1 (MTF M15/H1/H4/D1)",
                    "rank_score": score,
                    "entry_ref": an["entry_ref"],
                    "sl_ref": an["sl_ref"],
                    "tp_ref": an["tp_ref"],
                    "rr_ref": an["rr_ref"],
                    "reference_levels_type": "NON_EXECUTABLE_ANALYTICAL_REFERENCE",
                    "calibrated_probability": None,
                    "calibration_status": "UNAVAILABLE",
                    "expected_net_value": None,
                    "event_risk_flags": an.get("event_risk_flags", []),
                    "explanation": an["explanation"],
                    "rejection_reasons": rej,
                    "execution_eligible": False,
                    "analyzed_at_utc": an["analyzed_at_utc"],
                }
            )
        # Merge with existing ranked opportunities so partial provider failures never wipe valid rows
        merged: dict[str, dict[str, Any]] = {
            str(o.get("opp_id") or f"{o.get('market')}:{o.get('symbol')}"): o
            for o in (self.ranked_opportunities or [])
        }
        for o in opps:
            merged[str(o.get("opp_id") or f"{o.get('market')}:{o.get('symbol')}")] = o
        combined = sorted(merged.values(), key=lambda x: float(x.get("rank_score") or 0.0), reverse=True)
        self.ranked_opportunities = combined
        self._persist_opportunities(opps)
        for st in self.group_states.values():
            st.opportunity_count = sum(1 for o in combined if o.get("direction") in ("BUY", "SELL") and o.get("provider") == st.provider)
        return opps

    async def run_full_refresh(self) -> dict[str, Any]:
        """Single-flight full refresh of discovery, scans, forex intel, crypto BTC intel, and rankings."""
        async with self._scan_lock:
            counts = await self.discover_all_instruments()
            spot_st, fut_st, fx_st = await asyncio.gather(
                self.scan_crypto_spot(max_batch=80),
                self.scan_crypto_futures(max_batch=80),
                self.scan_forex_biquote(max_batch=100),
            )
            self._sync_mt5_group_state()
            self.compute_forex_intelligence()
            try:
                await self.analyze_crypto_intel("BTCUSDT")
            except Exception as exc:
                logger.debug("BTC crypto intel warning: {}", exc)
            opps = await self.refresh_ranked_opportunities(sample_symbols=8)
            self._persist_provider_health()
            return {
                "discovered": counts,
                "groups": {k: v.model_dump(mode="json") for k, v in self.group_states.items()},
                "opportunities_count": len(opps),
            }

    # ------------------------------------------------------------------
    # Dashboard & MOTI Read Helpers
    # ------------------------------------------------------------------

    def get_overview(self) -> dict[str, Any]:
        self._sync_mt5_group_state()
        total_spot = len(self.instruments["CRYPTO_SPOT"])
        total_fut = len(self.instruments["CRYPTO_FUTURES"])
        total_bq = len(self.instruments["FOREX_BIQUOTE"])
        bq_fx = sum(1 for r in self.instruments["FOREX_BIQUOTE"] if r.get("market") == "FOREX")
        mt5_total = self.group_states["MT5_BROKER"].total_available
        all_snaps = [r for grp in self.snapshots.values() for r in grp.values()]
        open_markets = sum(1 for r in all_snaps if r.market_state == "OPEN")
        closed_markets = sum(1 for r in all_snaps if r.market_state == "CLOSED")
        stale_markets = sum(1 for r in all_snaps if r.data_quality == "STALE")
        sources = self.di._all_sources()
        return {
            "totals": {
                "total_supported_instruments": total_spot + total_fut + total_bq + mt5_total,
                "crypto_spot_instruments": total_spot,
                "crypto_futures_instruments": total_fut,
                "biquote_active_7d_instruments": total_bq,
                "biquote_forex_instruments": bq_fx,
                "mt5_broker_instruments": mt5_total,
                "sampled_open_markets": open_markets,
                "sampled_closed_markets": closed_markets,
                "sampled_stale_markets": stale_markets,
                "live_providers": sum(1 for s in sources if s.status.value in ("HEALTHY", "CONNECTED")),
                "disconnected_providers": sum(1 for s in sources if s.status.value in ("DISCONNECTED", "DEGRADED", "INVALID_RESPONSE")),
            },
            "websocket": {
                "binance_spot_status": self._ws_status,
                "binance_spot_symbols_streaming": len(self._ws_prices),
                "binance_spot_last_msg_utc": self._ws_last_msg_utc,
                "binance_futures_status": "REST_FALLBACK",
                "biquote_signalr_available": True,
            },
            "scanner_groups": [g.model_dump(mode="json") for g in self.group_states.values()],
            "forex_intelligence": self.forex_overview_cache or self.compute_forex_intelligence(),
            "btc_crypto_intel": self.crypto_intel_cache.get("BTCUSDT"),
            "top_opportunities": self.ranked_opportunities[:20],
            "stale_symbols": [
                {"symbol": r.original_symbol, "market": r.market, "provider": r.provider, "freshness_seconds": r.freshness_seconds}
                for r in all_snaps
                if r.data_quality == "STALE"
            ][:50],
            "disconnected_providers": [
                {"id": s.id, "name": s.name, "status": s.status.value, "error": s.last_error}
                for s in sources
                if s.status.value in ("DISCONNECTED", "DEGRADED", "INVALID_RESPONSE", "AUTH_REQUIRED")
            ],
        }

    def list_scanner_items(self, group: str | None = None, search: str | None = None, limit: int = 120) -> list[dict[str, Any]]:
        groups = [group.upper()] if group and group.upper() in self.snapshots else list(self.snapshots.keys())
        items: list[UnifiedMarketRecord] = []
        for g in groups:
            items.extend(self.snapshots[g].values())
        if search:
            q = search.strip().upper()
            items = [r for r in items if q in r.original_symbol.upper() or q in r.market.upper()]
        items.sort(key=lambda r: float((r.metadata or {}).get("quote_volume_24h") or 0.0), reverse=True)
        return [r.model_dump(mode="json") for r in items[:limit]]

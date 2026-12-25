"""42+ Technical Indicators & Multi-Indicator Confluence Engine (M03 / M04).

All formulas use vectorized NumPy with strict minimum-lookback checks,
NaN/Inf sanitization, and 100% deterministic output (zero lookahead).
"""

from datetime import UTC, datetime
from typing import Any

import numpy as np

from app.intelligence.chart_ta.models import (
    ConfluenceResult,
    IndicatorCategory,
    IndicatorResult,
    TrendDirection,
)
from app.market_data.models import NormalizedCandle


def _sanitize(arr: np.ndarray) -> list[float | None]:
    """Convert NumPy float array to JSON-safe list with None for NaN/Inf."""
    out: list[float | None] = []
    for v in arr:
        fv = float(v)
        out.append(None if (np.isnan(fv) or np.isinf(fv)) else round(fv, 8))
    return out


def _latest(series: list[float | None]) -> float | None:
    for v in reversed(series):
        if v is not None:
            return v
    return None


def _sma(values: np.ndarray, period: int) -> np.ndarray:
    out = np.full(len(values), np.nan, dtype=np.float64)
    if period <= 0 or len(values) < period:
        return out
    csum = np.cumsum(np.insert(values, 0, 0.0))
    out[period - 1 :] = (csum[period:] - csum[:-period]) / period
    return out


def _ema(values: np.ndarray, period: int) -> np.ndarray:
    out = np.full(len(values), np.nan, dtype=np.float64)
    if period <= 0 or len(values) < period:
        return out
    alpha = 2.0 / (period + 1.0)
    out[period - 1] = float(np.mean(values[:period]))
    for i in range(period, len(values)):
        out[i] = alpha * values[i] + (1.0 - alpha) * out[i - 1]
    return out


def _wma(values: np.ndarray, period: int) -> np.ndarray:
    out = np.full(len(values), np.nan, dtype=np.float64)
    if period <= 0 or len(values) < period:
        return out
    weights = np.arange(1, period + 1, dtype=np.float64)
    denom = weights.sum()
    for i in range(period - 1, len(values)):
        out[i] = float(np.dot(values[i - period + 1 : i + 1], weights) / denom)
    return out


def _rma(values: np.ndarray, period: int) -> np.ndarray:
    """Wilder's smoothed moving average."""
    out = np.full(len(values), np.nan, dtype=np.float64)
    if period <= 0 or len(values) < period:
        return out
    out[period - 1] = float(np.mean(values[:period]))
    for i in range(period, len(values)):
        out[i] = (out[i - 1] * (period - 1) + values[i]) / period
    return out


def _true_range(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    prev_close = np.roll(close, 1)
    prev_close[0] = close[0]
    tr1 = high - low
    tr2 = np.abs(high - prev_close)
    tr3 = np.abs(low - prev_close)
    return np.maximum(tr1, np.maximum(tr2, tr3))


INDICATOR_CATALOG: list[dict[str, Any]] = [
    {"name": "SMA", "category": IndicatorCategory.MOVING_AVERAGE, "default_params": {"period": 20}},
    {"name": "EMA", "category": IndicatorCategory.MOVING_AVERAGE, "default_params": {"period": 20}},
    {"name": "WMA", "category": IndicatorCategory.MOVING_AVERAGE, "default_params": {"period": 20}},
    {
        "name": "VWMA",
        "category": IndicatorCategory.MOVING_AVERAGE,
        "default_params": {"period": 20},
    },
    {
        "name": "DEMA",
        "category": IndicatorCategory.MOVING_AVERAGE,
        "default_params": {"period": 20},
    },
    {
        "name": "TEMA",
        "category": IndicatorCategory.MOVING_AVERAGE,
        "default_params": {"period": 20},
    },
    {"name": "HMA", "category": IndicatorCategory.MOVING_AVERAGE, "default_params": {"period": 16}},
    {"name": "RSI", "category": IndicatorCategory.MOMENTUM, "default_params": {"period": 14}},
    {
        "name": "MACD",
        "category": IndicatorCategory.MOMENTUM,
        "default_params": {"fast": 12, "slow": 26, "signal": 9},
    },
    {
        "name": "STOCHASTIC",
        "category": IndicatorCategory.MOMENTUM,
        "default_params": {"k": 14, "d": 3},
    },
    {"name": "STOCH_RSI", "category": IndicatorCategory.MOMENTUM, "default_params": {"period": 14}},
    {"name": "CCI", "category": IndicatorCategory.MOMENTUM, "default_params": {"period": 20}},
    {"name": "ROC", "category": IndicatorCategory.MOMENTUM, "default_params": {"period": 12}},
    {"name": "ADX", "category": IndicatorCategory.MOMENTUM, "default_params": {"period": 14}},
    {"name": "AROON", "category": IndicatorCategory.MOMENTUM, "default_params": {"period": 25}},
    {
        "name": "WILLIAMS_R",
        "category": IndicatorCategory.MOMENTUM,
        "default_params": {"period": 14},
    },
    {"name": "MOMENTUM", "category": IndicatorCategory.MOMENTUM, "default_params": {"period": 10}},
    {"name": "TRIX", "category": IndicatorCategory.MOMENTUM, "default_params": {"period": 15}},
    {"name": "ULTIMATE_OSC", "category": IndicatorCategory.MOMENTUM, "default_params": {}},
    {
        "name": "SUPERTREND",
        "category": IndicatorCategory.TREND,
        "default_params": {"period": 10, "multiplier": 3.0},
    },
    {"name": "ICHIMOKU", "category": IndicatorCategory.TREND, "default_params": {}},
    {
        "name": "PSAR",
        "category": IndicatorCategory.TREND,
        "default_params": {"step": 0.02, "max_step": 0.2},
    },
    {"name": "MA_ALIGNMENT", "category": IndicatorCategory.TREND, "default_params": {}},
    {
        "name": "LINEAR_REG_SLOPE",
        "category": IndicatorCategory.TREND,
        "default_params": {"period": 14},
    },
    {"name": "ATR", "category": IndicatorCategory.VOLATILITY, "default_params": {"period": 14}},
    {"name": "NATR", "category": IndicatorCategory.VOLATILITY, "default_params": {"period": 14}},
    {
        "name": "BOLLINGER_BANDS",
        "category": IndicatorCategory.VOLATILITY,
        "default_params": {"period": 20, "std": 2.0},
    },
    {
        "name": "KELTNER_CHANNELS",
        "category": IndicatorCategory.VOLATILITY,
        "default_params": {"period": 20, "mult": 2.0},
    },
    {
        "name": "DONCHIAN_CHANNELS",
        "category": IndicatorCategory.VOLATILITY,
        "default_params": {"period": 20},
    },
    {"name": "STDDEV", "category": IndicatorCategory.VOLATILITY, "default_params": {"period": 20}},
    {"name": "OBV", "category": IndicatorCategory.VOLUME, "default_params": {}},
    {"name": "MFI", "category": IndicatorCategory.VOLUME, "default_params": {"period": 14}},
    {"name": "CMF", "category": IndicatorCategory.VOLUME, "default_params": {"period": 20}},
    {"name": "AD_LINE", "category": IndicatorCategory.VOLUME, "default_params": {}},
    {"name": "VWAP", "category": IndicatorCategory.VOLUME, "default_params": {}},
    {
        "name": "ANCHORED_VWAP",
        "category": IndicatorCategory.VOLUME,
        "default_params": {"anchor_index": 0},
    },
    {"name": "VPT", "category": IndicatorCategory.VOLUME, "default_params": {}},
    {"name": "PIVOT_STANDARD", "category": IndicatorCategory.LEVELS, "default_params": {}},
    {"name": "PIVOT_CAMARILLA", "category": IndicatorCategory.LEVELS, "default_params": {}},
    {
        "name": "FIB_RETRACEMENT_50",
        "category": IndicatorCategory.LEVELS,
        "default_params": {"lookback": 50},
    },
    {
        "name": "HIGHEST_HIGH",
        "category": IndicatorCategory.LEVELS,
        "default_params": {"period": 20},
    },
    {"name": "LOWEST_LOW", "category": IndicatorCategory.LEVELS, "default_params": {"period": 20}},
]


class IndicatorEngine:
    """Vectorized calculation engine for all 42 technical indicators."""

    def list_catalog(self) -> list[dict[str, Any]]:
        return INDICATOR_CATALOG

    def calculate(
        self,
        candles: list[NormalizedCandle],
        name: str,
        params: dict[str, Any] | None = None,
    ) -> IndicatorResult:
        """Compute a named indicator over chronological closed candles."""
        key = name.upper()
        p = params or {}
        now = datetime.now(UTC)
        tf = candles[-1].timeframe if candles else "UNKNOWN"
        n = len(candles)

        if n == 0:
            return IndicatorResult(
                name=key,
                category=IndicatorCategory.MOVING_AVERAGE,
                params=p,
                min_lookback=1,
                timeframe=tf,
                calculated_at_utc=now,
                valid=False,
                explanation="No candles supplied.",
            )

        h = np.array([c.high for c in candles], dtype=np.float64)
        l = np.array([c.low for c in candles], dtype=np.float64)  # noqa: E741
        c = np.array([c.close for c in candles], dtype=np.float64)
        v = np.array(
            [
                float(c_item.real_volume)
                if (not c_item.tick_volume and c_item.real_volume is not None)
                else float(c_item.tick_volume)
                for c_item in candles
            ],
            dtype=np.float64,
        )
        tp = (h + l + c) / 3.0

        cat = IndicatorCategory.MOVING_AVERAGE
        min_lb = 1
        series: dict[str, list[float | None]] = {}
        interp = TrendDirection.NEUTRAL
        expl = ""

        if key == "SMA":
            period = int(p.get("period", 20))
            min_lb = period
            arr = _sma(c, period)
            series["value"] = _sanitize(arr)
            if _latest(series["value"]) is not None:
                interp = (
                    TrendDirection.BULLISH
                    if c[-1] > _latest(series["value"])
                    else TrendDirection.BEARISH
                )
            expl = f"SMA({period})"

        elif key == "EMA":
            period = int(p.get("period", 20))
            min_lb = period
            arr = _ema(c, period)
            series["value"] = _sanitize(arr)
            if _latest(series["value"]) is not None:
                interp = (
                    TrendDirection.BULLISH
                    if c[-1] > _latest(series["value"])
                    else TrendDirection.BEARISH
                )
            expl = f"EMA({period})"

        elif key == "WMA":
            period = int(p.get("period", 20))
            min_lb = period
            series["value"] = _sanitize(_wma(c, period))
            expl = f"WMA({period})"

        elif key == "VWMA":
            period = int(p.get("period", 20))
            min_lb = period
            num = _sma(c * v, period)
            den = _sma(v, period)
            arr = np.where(den > 0, num / den, np.nan)
            series["value"] = _sanitize(arr)
            expl = f"VWMA({period})"

        elif key == "DEMA":
            period = int(p.get("period", 20))
            min_lb = period * 2
            e1 = _ema(c, period)
            valid_mask = ~np.isnan(e1)
            e2 = np.full(n, np.nan)
            if valid_mask.sum() >= period:
                e2[valid_mask] = _ema(e1[valid_mask], period)
            series["value"] = _sanitize(2.0 * e1 - e2)
            expl = f"DEMA({period})"

        elif key == "TEMA":
            period = int(p.get("period", 20))
            min_lb = period * 3
            e1 = _ema(c, period)
            e2 = np.full(n, np.nan)
            m1 = ~np.isnan(e1)
            if m1.sum() >= period:
                e2[m1] = _ema(e1[m1], period)
            e3 = np.full(n, np.nan)
            m2 = ~np.isnan(e2)
            if m2.sum() >= period:
                e3[m2] = _ema(e2[m2], period)
            series["value"] = _sanitize(3.0 * e1 - 3.0 * e2 + e3)
            expl = f"TEMA({period})"

        elif key == "HMA":
            period = int(p.get("period", 16))
            min_lb = period
            half = max(1, period // 2)
            sqrt_p = max(1, int(np.sqrt(period)))
            raw_hma = 2.0 * _wma(c, half) - _wma(c, period)
            mask = ~np.isnan(raw_hma)
            hma_arr = np.full(n, np.nan)
            if mask.sum() >= sqrt_p:
                hma_arr[mask] = _wma(raw_hma[mask], sqrt_p)
            series["value"] = _sanitize(hma_arr)
            expl = f"HMA({period})"

        elif key == "RSI":
            cat = IndicatorCategory.MOMENTUM
            period = int(p.get("period", 14))
            min_lb = period + 1
            delta = np.diff(c, prepend=c[0])
            gains = np.where(delta > 0, delta, 0.0)
            losses = np.where(delta < 0, -delta, 0.0)
            avg_g = _rma(gains, period)
            avg_l = _rma(losses, period)
            rs = np.full(n, np.nan, dtype=np.float64)
            pos_l = np.isfinite(avg_l) & (avg_l > 0.0) & np.isfinite(avg_g)
            np.divide(avg_g, avg_l, out=rs, where=pos_l)
            zero_l = np.isfinite(avg_l) & (avg_l == 0.0) & np.isfinite(avg_g)
            rs = np.where(zero_l, np.where(avg_g > 0.0, 100.0, 1.0), rs)
            rsi = 100.0 - (100.0 / (1.0 + rs))
            rsi[:period] = np.nan
            series["value"] = _sanitize(rsi)
            lv = _latest(series["value"])
            if lv is not None:
                interp = (
                    TrendDirection.BULLISH
                    if lv > 55
                    else (TrendDirection.BEARISH if lv < 45 else TrendDirection.NEUTRAL)
                )
            expl = f"RSI({period})"

        elif key == "MACD":
            cat = IndicatorCategory.MOMENTUM
            fast = int(p.get("fast", 12))
            slow = int(p.get("slow", 26))
            sig = int(p.get("signal", 9))
            min_lb = slow + sig
            macd_line = _ema(c, fast) - _ema(c, slow)
            m = ~np.isnan(macd_line)
            sig_line = np.full(n, np.nan)
            if m.sum() >= sig:
                sig_line[m] = _ema(macd_line[m], sig)
            hist = macd_line - sig_line
            series["value"] = _sanitize(macd_line)
            series["signal"] = _sanitize(sig_line)
            series["histogram"] = _sanitize(hist)
            lh = _latest(series["histogram"])
            if lh is not None:
                interp = (
                    TrendDirection.BULLISH
                    if lh > 0
                    else (TrendDirection.BEARISH if lh < 0 else TrendDirection.NEUTRAL)
                )
            expl = f"MACD({fast},{slow},{sig})"

        elif key == "STOCHASTIC":
            cat = IndicatorCategory.MOMENTUM
            kp = int(p.get("k", 14))
            dp = int(p.get("d", 3))
            min_lb = kp + dp
            k_arr = np.full(n, np.nan)
            for i in range(kp - 1, n):
                hh = np.max(h[i - kp + 1 : i + 1])
                ll = np.min(l[i - kp + 1 : i + 1])
                k_arr[i] = 50.0 if hh == ll else (c[i] - ll) / (hh - ll) * 100.0
            d_arr = np.full(n, np.nan)
            m = ~np.isnan(k_arr)
            if m.sum() >= dp:
                d_arr[m] = _sma(k_arr[m], dp)
            series["value"] = _sanitize(k_arr)
            series["d"] = _sanitize(d_arr)
            lk = _latest(series["value"])
            if lk is not None:
                interp = (
                    TrendDirection.BULLISH
                    if lk > 55
                    else (TrendDirection.BEARISH if lk < 45 else TrendDirection.NEUTRAL)
                )
            expl = f"Stochastic({kp},{dp})"

        elif key == "STOCH_RSI":
            cat = IndicatorCategory.MOMENTUM
            period = int(p.get("period", 14))
            min_lb = period * 2
            rsi_res = self.calculate(candles, "RSI", {"period": period})
            rsi_vals = np.array(
                [np.nan if x is None else x for x in rsi_res.series["value"]], dtype=np.float64
            )
            srsi = np.full(n, np.nan)
            for i in range(period * 2 - 1, n):
                win = rsi_vals[i - period + 1 : i + 1]
                if not np.any(np.isnan(win)):
                    lo, hi = np.min(win), np.max(win)
                    srsi[i] = 50.0 if hi == lo else (win[-1] - lo) / (hi - lo) * 100.0
            series["value"] = _sanitize(srsi)
            expl = f"StochRSI({period})"

        elif key == "CCI":
            cat = IndicatorCategory.MOMENTUM
            period = int(p.get("period", 20))
            min_lb = period
            sma_tp = _sma(tp, period)
            cci = np.full(n, np.nan)
            for i in range(period - 1, n):
                mad = np.mean(np.abs(tp[i - period + 1 : i + 1] - sma_tp[i]))
                cci[i] = 0.0 if mad == 0 else (tp[i] - sma_tp[i]) / (0.015 * mad)
            series["value"] = _sanitize(cci)
            expl = f"CCI({period})"

        elif key == "ROC":
            cat = IndicatorCategory.MOMENTUM
            period = int(p.get("period", 12))
            min_lb = period + 1
            roc = np.full(n, np.nan)
            for i in range(period, n):
                roc[i] = (
                    ((c[i] - c[i - period]) / c[i - period]) * 100.0
                    if c[i - period] != 0
                    else np.nan
                )
            series["value"] = _sanitize(roc)
            expl = f"ROC({period})"

        elif key == "ADX":
            cat = IndicatorCategory.MOMENTUM
            period = int(p.get("period", 14))
            min_lb = period * 2
            up_move = np.diff(h, prepend=h[0])
            down_move = -np.diff(l, prepend=l[0])
            plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
            minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
            tr = _true_range(h, l, c)
            atr = _rma(tr, period)
            pdi = np.where(atr > 0, 100.0 * _rma(plus_dm, period) / atr, np.nan)
            mdi = np.where(atr > 0, 100.0 * _rma(minus_dm, period) / atr, np.nan)
            dx = np.where((pdi + mdi) > 0, 100.0 * np.abs(pdi - mdi) / (pdi + mdi), np.nan)
            adx = np.full(n, np.nan)
            m = ~np.isnan(dx)
            if m.sum() >= period:
                adx[m] = _rma(dx[m], period)
            series["value"] = _sanitize(adx)
            series["plus_di"] = _sanitize(pdi)
            series["minus_di"] = _sanitize(mdi)
            if _latest(series["plus_di"]) is not None and _latest(series["minus_di"]) is not None:
                interp = (
                    TrendDirection.BULLISH
                    if _latest(series["plus_di"]) > _latest(series["minus_di"])
                    else TrendDirection.BEARISH
                )  # type: ignore[operator]
            expl = f"ADX({period})"

        elif key == "AROON":
            cat = IndicatorCategory.MOMENTUM
            period = int(p.get("period", 25))
            min_lb = period + 1
            up = np.full(n, np.nan)
            dn = np.full(n, np.nan)
            for i in range(period, n):
                win_h = h[i - period : i + 1]
                win_l = l[i - period : i + 1]
                up[i] = (np.argmax(win_h) / period) * 100.0
                dn[i] = (np.argmin(win_l) / period) * 100.0
            series["value"] = _sanitize(up - dn)
            series["aroon_up"] = _sanitize(up)
            series["aroon_down"] = _sanitize(dn)
            expl = f"Aroon({period})"

        elif key == "WILLIAMS_R":
            cat = IndicatorCategory.MOMENTUM
            period = int(p.get("period", 14))
            min_lb = period
            wr = np.full(n, np.nan)
            for i in range(period - 1, n):
                hh, ll = np.max(h[i - period + 1 : i + 1]), np.min(l[i - period + 1 : i + 1])
                wr[i] = -50.0 if hh == ll else ((hh - c[i]) / (hh - ll)) * -100.0
            series["value"] = _sanitize(wr)
            expl = f"Williams %R({period})"

        elif key == "MOMENTUM":
            cat = IndicatorCategory.MOMENTUM
            period = int(p.get("period", 10))
            min_lb = period + 1
            mom = np.full(n, np.nan)
            mom[period:] = c[period:] - c[:-period]
            series["value"] = _sanitize(mom)
            expl = f"Momentum({period})"

        elif key == "TRIX":
            cat = IndicatorCategory.MOMENTUM
            period = int(p.get("period", 15))
            min_lb = period * 3
            e1 = _ema(c, period)
            e2 = np.full(n, np.nan)
            m1 = ~np.isnan(e1)
            if m1.sum() >= period:
                e2[m1] = _ema(e1[m1], period)
            e3 = np.full(n, np.nan)
            m2 = ~np.isnan(e2)
            if m2.sum() >= period:
                e3[m2] = _ema(e2[m2], period)
            trix = np.full(n, np.nan)
            for i in range(1, n):
                if not np.isnan(e3[i]) and not np.isnan(e3[i - 1]) and e3[i - 1] != 0:
                    trix[i] = ((e3[i] - e3[i - 1]) / e3[i - 1]) * 100.0
            series["value"] = _sanitize(trix)
            expl = f"TRIX({period})"

        elif key == "ULTIMATE_OSC":
            cat = IndicatorCategory.MOMENTUM
            min_lb = 29
            prev_c = np.roll(c, 1)
            prev_c[0] = c[0]
            bp = c - np.minimum(l, prev_c)
            tr = np.maximum(h, prev_c) - np.minimum(l, prev_c)
            uo = np.full(n, np.nan)
            for i in range(28, n):
                a7 = np.sum(bp[i - 6 : i + 1]) / max(np.sum(tr[i - 6 : i + 1]), 1e-12)
                a14 = np.sum(bp[i - 13 : i + 1]) / max(np.sum(tr[i - 13 : i + 1]), 1e-12)
                a28 = np.sum(bp[i - 27 : i + 1]) / max(np.sum(tr[i - 27 : i + 1]), 1e-12)
                uo[i] = 100.0 * (4 * a7 + 2 * a14 + a28) / 7.0
            series["value"] = _sanitize(uo)
            expl = "Ultimate Oscillator(7,14,28)"

        elif key == "SUPERTREND":
            cat = IndicatorCategory.TREND
            period = int(p.get("period", 10))
            mult = float(p.get("multiplier", 3.0))
            min_lb = period + 1
            atr = _rma(_true_range(h, l, c), period)
            hl2 = (h + l) / 2.0
            ub = hl2 + mult * atr
            lb = hl2 - mult * atr
            st_line = np.full(n, np.nan)
            direction = np.ones(n)
            for i in range(period, n):
                if np.isnan(atr[i]):
                    continue
                if i == period:
                    st_line[i] = lb[i] if c[i] >= hl2[i] else ub[i]
                    direction[i] = 1.0 if c[i] >= hl2[i] else -1.0
                else:
                    if c[i] > ub[i - 1]:
                        direction[i] = 1.0
                    elif c[i] < lb[i - 1]:
                        direction[i] = -1.0
                    else:
                        direction[i] = direction[i - 1]
                    st_line[i] = lb[i] if direction[i] > 0 else ub[i]
            series["value"] = _sanitize(st_line)
            series["direction"] = _sanitize(direction)
            interp = TrendDirection.BULLISH if direction[-1] > 0 else TrendDirection.BEARISH
            expl = f"Supertrend({period},{mult})"

        elif key == "ICHIMOKU":
            cat = IndicatorCategory.TREND
            min_lb = 52
            tenkan = np.full(n, np.nan)
            kijun = np.full(n, np.nan)
            senkou_a = np.full(n, np.nan)
            senkou_b = np.full(n, np.nan)
            for i in range(8, n):
                tenkan[i] = (np.max(h[i - 8 : i + 1]) + np.min(l[i - 8 : i + 1])) / 2.0
            for i in range(25, n):
                kijun[i] = (np.max(h[i - 25 : i + 1]) + np.min(l[i - 25 : i + 1])) / 2.0
                senkou_a[i] = (tenkan[i] + kijun[i]) / 2.0
            for i in range(51, n):
                senkou_b[i] = (np.max(h[i - 51 : i + 1]) + np.min(l[i - 51 : i + 1])) / 2.0
            series["value"] = _sanitize(tenkan)
            series["kijun"] = _sanitize(kijun)
            series["senkou_a"] = _sanitize(senkou_a)
            series["senkou_b"] = _sanitize(senkou_b)
            if _latest(series["value"]) and _latest(series["kijun"]):
                interp = (
                    TrendDirection.BULLISH
                    if _latest(series["value"]) > _latest(series["kijun"])
                    else TrendDirection.BEARISH
                )  # type: ignore[operator]
            expl = "Ichimoku(9,26,52)"

        elif key == "PSAR":
            cat = IndicatorCategory.TREND
            step = float(p.get("step", 0.02))
            max_step = float(p.get("max_step", 0.2))
            min_lb = 2
            psar = np.copy(c)
            bull = True
            af = step
            ep = h[0]
            hp, lp = h[0], l[0]
            for i in range(1, n):
                psar[i] = psar[i - 1] + af * (ep - psar[i - 1])
                if bull:
                    if l[i] < psar[i]:
                        bull = False
                        psar[i] = hp
                        lp = l[i]
                        af = step
                        ep = l[i]
                    else:
                        if h[i] > hp:
                            hp = h[i]
                            ep = h[i]
                            af = min(af + step, max_step)
                else:
                    if h[i] > psar[i]:
                        bull = True
                        psar[i] = lp
                        hp = h[i]
                        af = step
                        ep = h[i]
                    else:
                        if l[i] < lp:
                            lp = l[i]
                            ep = l[i]
                            af = min(af + step, max_step)
            series["value"] = _sanitize(psar)
            interp = TrendDirection.BULLISH if c[-1] > psar[-1] else TrendDirection.BEARISH
            expl = f"Parabolic SAR({step},{max_step})"

        elif key == "MA_ALIGNMENT":
            cat = IndicatorCategory.TREND
            min_lb = 50
            e10, e20, e50 = _ema(c, 10), _ema(c, 20), _ema(c, 50)
            score = np.where(
                (e10 > e20) & (e20 > e50), 1.0, np.where((e10 < e20) & (e20 < e50), -1.0, 0.0)
            )
            score[:49] = np.nan
            series["value"] = _sanitize(score)
            lv = _latest(series["value"])
            if lv is not None:
                interp = (
                    TrendDirection.BULLISH
                    if lv > 0
                    else (TrendDirection.BEARISH if lv < 0 else TrendDirection.NEUTRAL)
                )
            expl = "EMA(10,20,50) Alignment"

        elif key == "LINEAR_REG_SLOPE":
            cat = IndicatorCategory.TREND
            period = int(p.get("period", 14))
            min_lb = period
            slope = np.full(n, np.nan)
            x = np.arange(period, dtype=np.float64)
            x_mean = np.mean(x)
            denom = np.sum((x - x_mean) ** 2)
            for i in range(period - 1, n):
                y = c[i - period + 1 : i + 1]
                slope[i] = np.sum((x - x_mean) * (y - np.mean(y))) / denom
            series["value"] = _sanitize(slope)
            expl = f"Linear Regression Slope({period})"

        elif key in {"ATR", "NATR"}:
            cat = IndicatorCategory.VOLATILITY
            period = int(p.get("period", 14))
            min_lb = period + 1
            atr = _rma(_true_range(h, l, c), period)
            arr = (atr / c) * 100.0 if key == "NATR" else atr
            series["value"] = _sanitize(arr)
            expl = f"{key}({period})"

        elif key == "BOLLINGER_BANDS":
            cat = IndicatorCategory.VOLATILITY
            period = int(p.get("period", 20))
            std_mult = float(p.get("std", 2.0))
            min_lb = period
            mid = _sma(c, period)
            sd = np.full(n, np.nan)
            for i in range(period - 1, n):
                sd[i] = float(np.std(c[i - period + 1 : i + 1], ddof=0))
            series["value"] = _sanitize(mid)
            series["upper"] = _sanitize(mid + std_mult * sd)
            series["lower"] = _sanitize(mid - std_mult * sd)
            expl = f"BollingerBands({period},{std_mult})"

        elif key == "KELTNER_CHANNELS":
            cat = IndicatorCategory.VOLATILITY
            period = int(p.get("period", 20))
            mult = float(p.get("mult", 2.0))
            min_lb = period
            mid = _ema(c, period)
            atr = _rma(_true_range(h, l, c), period)
            series["value"] = _sanitize(mid)
            series["upper"] = _sanitize(mid + mult * atr)
            series["lower"] = _sanitize(mid - mult * atr)
            expl = f"KeltnerChannels({period},{mult})"

        elif key == "DONCHIAN_CHANNELS":
            cat = IndicatorCategory.VOLATILITY
            period = int(p.get("period", 20))
            min_lb = period
            up = np.full(n, np.nan)
            lo = np.full(n, np.nan)
            for i in range(period - 1, n):
                up[i] = np.max(h[i - period + 1 : i + 1])
                lo[i] = np.min(l[i - period + 1 : i + 1])
            series["upper"] = _sanitize(up)
            series["lower"] = _sanitize(lo)
            series["value"] = _sanitize((up + lo) / 2.0)
            expl = f"DonchianChannels({period})"

        elif key == "STDDEV":
            cat = IndicatorCategory.VOLATILITY
            period = int(p.get("period", 20))
            min_lb = period
            sd = np.full(n, np.nan)
            for i in range(period - 1, n):
                sd[i] = float(np.std(c[i - period + 1 : i + 1], ddof=0))
            series["value"] = _sanitize(sd)
            expl = f"StdDev({period})"

        elif key == "OBV":
            cat = IndicatorCategory.VOLUME
            obv = np.zeros(n, dtype=np.float64)
            for i in range(1, n):
                obv[i] = obv[i - 1] + (
                    v[i] if c[i] > c[i - 1] else (-v[i] if c[i] < c[i - 1] else 0.0)
                )
            series["value"] = _sanitize(obv)
            expl = "On-Balance Volume (tick volume)"

        elif key == "MFI":
            cat = IndicatorCategory.VOLUME
            period = int(p.get("period", 14))
            min_lb = period + 1
            rmf = tp * v
            mfi = np.full(n, np.nan)
            for i in range(period, n):
                pos = sum(rmf[j] for j in range(i - period + 1, i + 1) if tp[j] > tp[j - 1])
                neg = sum(rmf[j] for j in range(i - period + 1, i + 1) if tp[j] < tp[j - 1])
                mfi[i] = 100.0 if neg == 0 else 100.0 - (100.0 / (1.0 + pos / neg))
            series["value"] = _sanitize(mfi)
            expl = f"MFI({period})"

        elif key == "CMF":
            cat = IndicatorCategory.VOLUME
            period = int(p.get("period", 20))
            min_lb = period
            mfm = np.where((h - l) > 0, ((c - l) - (h - c)) / (h - l), 0.0)
            mfv = mfm * v
            cmf = np.full(n, np.nan)
            for i in range(period - 1, n):
                vol_sum = np.sum(v[i - period + 1 : i + 1])
                cmf[i] = np.sum(mfv[i - period + 1 : i + 1]) / vol_sum if vol_sum > 0 else 0.0
            series["value"] = _sanitize(cmf)
            expl = f"CMF({period})"

        elif key == "AD_LINE":
            cat = IndicatorCategory.VOLUME
            mfm = np.where((h - l) > 0, ((c - l) - (h - c)) / (h - l), 0.0)
            series["value"] = _sanitize(np.cumsum(mfm * v))
            expl = "Accumulation/Distribution Line"

        elif key in {"VWAP", "ANCHORED_VWAP"}:
            cat = IndicatorCategory.VOLUME
            anchor = max(0, min(int(p.get("anchor_index", 0)), n - 1))
            vwap = np.full(n, np.nan)
            cum_pv = np.cumsum(tp[anchor:] * v[anchor:])
            cum_v = np.cumsum(v[anchor:])
            vwap[anchor:] = np.where(cum_v > 0, cum_pv / cum_v, tp[anchor:])
            series["value"] = _sanitize(vwap)
            if _latest(series["value"]) is not None:
                interp = (
                    TrendDirection.BULLISH
                    if c[-1] > _latest(series["value"])
                    else TrendDirection.BEARISH
                )  # type: ignore[operator]
            expl = f"{key}(anchor={anchor})"

        elif key == "VPT":
            cat = IndicatorCategory.VOLUME
            vpt = np.zeros(n, dtype=np.float64)
            for i in range(1, n):
                pct = (c[i] - c[i - 1]) / c[i - 1] if c[i - 1] != 0 else 0.0
                vpt[i] = vpt[i - 1] + v[i] * pct
            series["value"] = _sanitize(vpt)
            expl = "Volume Price Trend"

        elif key == "PIVOT_STANDARD":
            cat = IndicatorCategory.LEVELS
            min_lb = 2
            pp = (h[-2] + l[-2] + c[-2]) / 3.0 if n >= 2 else (h[-1] + l[-1] + c[-1]) / 3.0
            r1 = 2 * pp - (l[-2] if n >= 2 else l[-1])
            s1 = 2 * pp - (h[-2] if n >= 2 else h[-1])
            series["value"] = [round(float(pp), 8)]
            series["r1"] = [round(float(r1), 8)]
            series["s1"] = [round(float(s1), 8)]
            expl = "Standard Floor Pivot"

        elif key == "PIVOT_CAMARILLA":
            cat = IndicatorCategory.LEVELS
            min_lb = 2
            idx = -2 if n >= 2 else -1
            rng = h[idx] - l[idx]
            r3 = c[idx] + rng * 1.1 / 4.0
            s3 = c[idx] - rng * 1.1 / 4.0
            series["value"] = [round(float(c[idx]), 8)]
            series["r3"] = [round(float(r3), 8)]
            series["s3"] = [round(float(s3), 8)]
            expl = "Camarilla Pivot"

        elif key == "FIB_RETRACEMENT_50":
            cat = IndicatorCategory.LEVELS
            lb = min(int(p.get("lookback", 50)), n)
            mid = (np.max(h[-lb:]) + np.min(l[-lb:])) / 2.0
            series["value"] = [round(float(mid), 8)]
            expl = f"50% Fib Retracement (lookback={lb})"

        elif key == "HIGHEST_HIGH":
            cat = IndicatorCategory.LEVELS
            period = int(p.get("period", 20))
            min_lb = period
            hh = np.full(n, np.nan)
            for i in range(period - 1, n):
                hh[i] = np.max(h[i - period + 1 : i + 1])
            series["value"] = _sanitize(hh)
            expl = f"HighestHigh({period})"

        elif key == "LOWEST_LOW":
            cat = IndicatorCategory.LEVELS
            period = int(p.get("period", 20))
            min_lb = period
            ll = np.full(n, np.nan)
            for i in range(period - 1, n):
                ll[i] = np.min(l[i - period + 1 : i + 1])
            series["value"] = _sanitize(ll)
            expl = f"LowestLow({period})"

        else:
            return IndicatorResult(
                name=key,
                category=cat,
                params=p,
                min_lookback=1,
                timeframe=tf,
                calculated_at_utc=now,
                valid=False,
                explanation=f"Unsupported indicator '{name}'.",
            )

        latest_val = _latest(series.get("value", []))
        return IndicatorResult(
            name=key,
            category=cat,
            params=p,
            min_lookback=min_lb,
            timeframe=tf,
            calculated_at_utc=now,
            latest_value=latest_val,
            series=series,
            interpretation=interp,
            explanation=expl,
            valid=(n >= min_lb and latest_val is not None),
        )


def evaluate_confluence(
    candles: list[NormalizedCandle],
    indicator_engine: IndicatorEngine,
    indicators: list[str] | None = None,
) -> ConfluenceResult:
    """Evaluate multi-indicator agreement and conflicts without generating trade orders."""
    selected = indicators or [
        "EMA",
        "RSI",
        "MACD",
        "STOCHASTIC",
        "ADX",
        "SUPERTREND",
        "ICHIMOKU",
        "VWAP",
        "MA_ALIGNMENT",
    ]
    tf = candles[-1].timeframe if candles else "UNKNOWN"
    contributions: list[dict[str, Any]] = []
    bull = 0
    bear = 0
    neut = 0

    for name in selected:
        res = indicator_engine.calculate(candles, name)
        if not res.valid:
            neut += 1
            contributions.append(
                {"name": name, "direction": "NEUTRAL", "reason": "Insufficient lookback"}
            )
            continue
        if res.interpretation == TrendDirection.BULLISH:
            bull += 1
        elif res.interpretation == TrendDirection.BEARISH:
            bear += 1
        else:
            neut += 1
        contributions.append(
            {
                "name": res.name,
                "direction": res.interpretation.value,
                "latest_value": res.latest_value,
            }
        )

    total = max(len(selected), 1)
    if bull > bear:
        overall = TrendDirection.BULLISH
        score = round((bull / total) * 100.0, 2)
    elif bear > bull:
        overall = TrendDirection.BEARISH
        score = round((bear / total) * 100.0, 2)
    else:
        overall = TrendDirection.NEUTRAL
        score = round((neut / total) * 100.0, 2)

    conflicting = bull > 0 and bear > 0
    return ConfluenceResult(
        timeframe=tf,
        overall_direction=overall,
        confluence_score=score,
        bullish_count=bull,
        bearish_count=bear,
        neutral_count=neut,
        conflicting=conflicting,
        contributions=contributions,
        summary=(
            f"{overall.value} confluence ({score:.1f}%): "
            f"{bull} bullish, {bear} bearish, {neut} neutral"
            + (" [CONFLICTING]" if conflicting else "")
        ),
    )

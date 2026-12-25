"""10 Distinct Crypto Futures Strategy Families (§10).

Each strategy has independent entry/exit/invalidation logic, parameters, supported
timeframes, regime eligibility, and strict anti-lookahead closed-bar evaluation.
Derivatives/orderflow-dependent strategies explicitly return INSUFFICIENT_DATA when
their required live feeds are absent (never fabricated from OHLCV alone).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.crypto_futures.models import (
    DerivativesMetricsSnapshot,
    FuturesCandle,
    FuturesRegime,
    MTFAnalysisResult,
    TimeframeSnapshot,
)


@dataclass
class StrategyEvalResult:
    strategy_id: str
    strategy_version: str
    direction: str  # LONG | SHORT | WAIT | INSUFFICIENT_DATA
    entry_ref: float | None = None
    entry_low: float | None = None
    entry_high: float | None = None
    stop_loss: float | None = None
    tp1: float | None = None
    tp2: float | None = None
    trigger_condition: str = ""
    invalidation_conditions: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    raw_strength: float = 0.0  # 0..100 structural alignment (NOT calibrated win probability!)


def _ema_arr(vals: np.ndarray, p: int) -> np.ndarray:
    out = np.full(len(vals), np.nan, dtype=np.float64)
    if len(vals) < p or p <= 0:
        return out
    alpha = 2.0 / (p + 1.0)
    out[p - 1] = float(np.mean(vals[:p]))
    for i in range(p, len(vals)):
        out[i] = alpha * vals[i] + (1.0 - alpha) * out[i - 1]
    return out


def _rsi_last(closes: np.ndarray, p: int = 14) -> float | None:
    if len(closes) < p + 2:
        return None
    d = np.diff(closes)
    g = np.where(d > 0, d, 0.0)
    l = np.where(d < 0, -d, 0.0)
    ag = float(np.mean(g[:p]))
    al = float(np.mean(l[:p]))
    for i in range(p, len(g)):
        ag = (ag * (p - 1) + g[i]) / p
        al = (al * (p - 1) + l[i]) / p
    if al <= 1e-12:
        return 100.0
    return 100.0 - (100.0 / (1.0 + ag / al))


def _atr_arr(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, p: int = 14) -> np.ndarray:
    prev_c = np.roll(closes, 1)
    prev_c[0] = closes[0]
    tr = np.maximum(highs - lows, np.maximum(np.abs(highs - prev_c), np.abs(lows - prev_c)))
    out = np.full(len(closes), np.nan, dtype=np.float64)
    if len(tr) < p:
        return out
    out[p - 1] = float(np.mean(tr[:p]))
    for i in range(p, len(tr)):
        out[i] = (out[i - 1] * (p - 1) + tr[i]) / p
    return out


def _adx_last(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, p: int = 14) -> float | None:
    if len(closes) < p * 2 + 2:
        return None
    up = np.diff(highs)
    dn = -np.diff(lows)
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    ndm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = np.maximum(
        highs[1:] - lows[1:],
        np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])),
    )
    atr = float(np.mean(tr[:p]))
    sp = float(np.mean(pdm[:p]))
    sn = float(np.mean(ndm[:p]))
    dxs = []
    for i in range(p, len(tr)):
        atr = (atr * (p - 1) + tr[i]) / p
        sp = (sp * (p - 1) + pdm[i]) / p
        sn = (sn * (p - 1) + ndm[i]) / p
        pdi = 100.0 * sp / max(atr, 1e-12)
        ndi = 100.0 * sn / max(atr, 1e-12)
        dx = 100.0 * abs(pdi - ndi) / max(pdi + ndi, 1e-12)
        dxs.append(dx)
    return float(np.mean(dxs[-p:])) if len(dxs) >= p else None


def _levels(direction: str, entry: float, atr: float, sl_mult: float, tp1_r: float, tp2_r: float) -> tuple[float, float, float, float, float]:
    risk = max(atr * sl_mult, entry * 0.0025)  # floor 25 bps to prevent micro-noise stops
    band = atr * 0.15
    if direction == "LONG":
        return (
            round(entry - band, 8),
            round(entry + band, 8),
            round(entry - risk, 8),
            round(entry + risk * tp1_r, 8),
            round(entry + risk * tp2_r, 8),
        )
    return (
        round(entry - band, 8),
        round(entry + band, 8),
        round(entry + risk, 8),
        round(entry - risk * tp1_r, 8),
        round(entry - risk * tp2_r, 8),
    )


class CryptoFuturesStrategy:
    """Base contract for independent Crypto Futures strategy families."""

    strategy_id: str = ""
    version: str = "1.0.0"
    family: str = ""
    description: str = ""
    supported_timeframes: tuple[str, ...] = ("M15", "M30", "H1", "H4")
    eligible_regimes: tuple[FuturesRegime, ...] = ()
    requires_derivatives: bool = False
    requires_orderflow: bool = False
    default_params: dict[str, Any] = {}

    def evaluate_bars(
        self,
        closes: np.ndarray,
        highs: np.ndarray,
        lows: np.ndarray,
        vols: np.ndarray,
        regime: FuturesRegime | None = None,
        params: dict[str, Any] | None = None,
        *,
        derivatives: DerivativesMetricsSnapshot | None = None,
        mtf: MTFAnalysisResult | None = None,
        snap: TimeframeSnapshot | None = None,
    ) -> StrategyEvalResult:
        raise NotImplementedError

    def metadata(self) -> dict[str, Any]:
        return {
            "strategy_id": self.strategy_id,
            "version": self.version,
            "family": self.family,
            "description": self.description,
            "supported_timeframes": list(self.supported_timeframes),
            "eligible_regimes": [r.value for r in self.eligible_regimes],
            "requires_derivatives": self.requires_derivatives,
            "requires_orderflow": self.requires_orderflow,
            "default_params": dict(self.default_params),
        }


class TrendFollowingStrategy(CryptoFuturesStrategy):
    strategy_id = "CF_TREND_FOLLOWING"
    family = "TREND_FOLLOWING"
    description = "EMA fast/slow/anchor alignment with ADX trend-strength gate and ATR trailing stop."
    supported_timeframes = ("M15", "M30", "H1", "H4", "D1")
    eligible_regimes = (
        FuturesRegime.STRONG_UPTREND, FuturesRegime.UPTREND,
        FuturesRegime.STRONG_DOWNTREND, FuturesRegime.DOWNTREND,
    )
    default_params = {"ema_fast": 21, "ema_slow": 55, "adx_min": 22.0, "sl_atr": 1.8, "tp1_r": 1.5, "tp2_r": 2.8}

    def evaluate_bars(self, closes, highs, lows, vols, regime=None, params=None, **kw):
        p = {**self.default_params, **(params or {})}
        if len(closes) < max(60, int(p["ema_slow"]) + 5):
            return StrategyEvalResult(self.strategy_id, self.version, "INSUFFICIENT_DATA", reasons=["Need >=60 closed bars"])
        ef = _ema_arr(closes, int(p["ema_fast"]))
        es = _ema_arr(closes, int(p["ema_slow"]))
        atr = _atr_arr(highs, lows, closes, 14)[-1]
        adx = _adx_last(highs, lows, closes, 14) or 0.0
        if not np.isfinite(atr) or atr <= 0:
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["ATR unavailable"])
        c = float(closes[-1])
        if adx < float(p["adx_min"]):
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=[f"ADX {adx:.1f} < {p['adx_min']}"])
        if ef[-1] > es[-1] and ef[-1] > ef[-4] and c > ef[-1] and closes[-2] >= es[-2]:
            lo, hi, sl, tp1, tp2 = _levels("LONG", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "LONG", c, lo, hi, sl, tp1, tp2,
                trigger_condition=f"Close above EMA{p['ema_fast']} with EMA{p['ema_fast']}>EMA{p['ema_slow']} and ADX>={p['adx_min']}",
                invalidation_conditions=[f"Closed candle below EMA{p['ema_slow']} ({es[-1]:.6g})", f"SL hit at {sl:.6g}"],
                reasons=[f"Rising EMA{p['ema_fast']} ({ef[-1]:.6g}) > EMA{p['ema_slow']} ({es[-1]:.6g}), ADX={adx:.1f}"],
                raw_strength=min(85.0, 50.0 + adx * 0.8),
            )
        if ef[-1] < es[-1] and ef[-1] < ef[-4] and c < ef[-1] and closes[-2] <= es[-2]:
            lo, hi, sl, tp1, tp2 = _levels("SHORT", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "SHORT", c, lo, hi, sl, tp1, tp2,
                trigger_condition=f"Close below EMA{p['ema_fast']} with EMA{p['ema_fast']}<EMA{p['ema_slow']} and ADX>={p['adx_min']}",
                invalidation_conditions=[f"Closed candle above EMA{p['ema_slow']} ({es[-1]:.6g})", f"SL hit at {sl:.6g}"],
                reasons=[f"Falling EMA{p['ema_fast']} ({ef[-1]:.6g}) < EMA{p['ema_slow']} ({es[-1]:.6g}), ADX={adx:.1f}"],
                raw_strength=min(85.0, 50.0 + adx * 0.8),
            )
        return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["EMA trend alignment incomplete"])


class MomentumStrategy(CryptoFuturesStrategy):
    strategy_id = "CF_MOMENTUM"
    family = "MOMENTUM"
    description = "ROC + MACD histogram acceleration + RSI directional zone confirmed by Relative Volume."
    supported_timeframes = ("M5", "M15", "M30", "H1", "H4")
    eligible_regimes = (
        FuturesRegime.UPTREND, FuturesRegime.STRONG_UPTREND,
        FuturesRegime.DOWNTREND, FuturesRegime.STRONG_DOWNTREND, FuturesRegime.BREAKOUT,
    )
    default_params = {"roc_len": 10, "rvol_min": 1.15, "sl_atr": 1.6, "tp1_r": 1.4, "tp2_r": 2.4}

    def evaluate_bars(self, closes, highs, lows, vols, regime=None, params=None, **kw):
        p = {**self.default_params, **(params or {})}
        if len(closes) < 40:
            return StrategyEvalResult(self.strategy_id, self.version, "INSUFFICIENT_DATA", reasons=["Need >=40 closed bars"])
        e12 = _ema_arr(closes, 12)
        e26 = _ema_arr(closes, 26)
        macd = e12 - e26
        sig = _ema_arr(np.where(np.isfinite(macd), macd, 0.0), 9)
        hist = macd - sig
        rsi = _rsi_last(closes, 14) or 50.0
        roc = (closes[-1] - closes[-1 - int(p["roc_len"])]) / max(closes[-1 - int(p["roc_len"])], 1e-12) * 100.0
        avg_v = float(np.mean(vols[-21:-1])) if len(vols) >= 21 else 0.0
        rvol = float(vols[-1] / avg_v) if avg_v > 0 else 1.0
        atr = _atr_arr(highs, lows, closes, 14)[-1]
        if not np.isfinite(atr) or atr <= 0:
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["ATR unavailable"])
        c = float(closes[-1])
        if hist[-1] > 0 and hist[-1] > hist[-2] and 52.0 <= rsi <= 72.0 and roc > 0.35 and rvol >= p["rvol_min"]:
            lo, hi, sl, tp1, tp2 = _levels("LONG", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "LONG", c, lo, hi, sl, tp1, tp2,
                trigger_condition="Accelerating positive MACD hist + RSI 52-72 + RVOL surge",
                invalidation_conditions=["MACD histogram flips negative", f"SL hit at {sl:.6g}"],
                reasons=[f"MACD hist rising, RSI={rsi:.1f}, ROC={roc:.2f}%, RVOL={rvol:.2f}x"],
                raw_strength=min(82.0, 50.0 + rvol * 10.0 + min(abs(roc), 2.0) * 6.0),
            )
        if hist[-1] < 0 and hist[-1] < hist[-2] and 28.0 <= rsi <= 48.0 and roc < -0.35 and rvol >= p["rvol_min"]:
            lo, hi, sl, tp1, tp2 = _levels("SHORT", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "SHORT", c, lo, hi, sl, tp1, tp2,
                trigger_condition="Accelerating negative MACD hist + RSI 28-48 + RVOL surge",
                invalidation_conditions=["MACD histogram flips positive", f"SL hit at {sl:.6g}"],
                reasons=[f"MACD hist falling, RSI={rsi:.1f}, ROC={roc:.2f}%, RVOL={rvol:.2f}x"],
                raw_strength=min(82.0, 50.0 + rvol * 10.0 + min(abs(roc), 2.0) * 6.0),
            )
        return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=[f"No momentum surge (RSI={rsi:.1f}, ROC={roc:.2f}%, RVOL={rvol:.2f}x)"])


class BreakoutRetestStrategy(CryptoFuturesStrategy):
    strategy_id = "CF_BREAKOUT_RETEST"
    family = "BREAKOUT_RETEST"
    description = "Prior 20-bar Donchian breakout followed by held retest wick and volume confirmation."
    supported_timeframes = ("M15", "M30", "H1", "H4")
    eligible_regimes = (FuturesRegime.BREAKOUT, FuturesRegime.LOW_VOLATILITY)
    default_params = {"lookback": 20, "rvol_min": 1.2, "sl_atr": 1.5, "tp1_r": 1.8, "tp2_r": 3.0}

    def evaluate_bars(self, closes, highs, lows, vols, regime=None, params=None, **kw):
        p = {**self.default_params, **(params or {})}
        lb = int(p["lookback"])
        if len(closes) < lb + 6:
            return StrategyEvalResult(self.strategy_id, self.version, "INSUFFICIENT_DATA", reasons=[f"Need >={lb+6} closed bars"])
        ch_hi = float(np.max(highs[-lb - 2 : -2]))
        ch_lo = float(np.min(lows[-lb - 2 : -2]))
        atr = _atr_arr(highs, lows, closes, 14)[-1]
        if not np.isfinite(atr) or atr <= 0:
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["ATR unavailable"])
        avg_v = float(np.mean(vols[-22:-2]))
        rvol = float(max(vols[-1], vols[-2]) / avg_v) if avg_v > 0 else 1.0
        c = float(closes[-1])
        # Bullish breakout (-2) + held retest (-1 touches zone and closes above)
        if closes[-2] > ch_hi and lows[-1] <= ch_hi + atr * 0.35 and c > ch_hi and rvol >= p["rvol_min"]:
            lo, hi, sl, tp1, tp2 = _levels("LONG", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "LONG", c, lo, hi, sl, tp1, tp2,
                trigger_condition=f"Retest held above broken {lb}-bar high ({ch_hi:.6g})",
                invalidation_conditions=[f"Close back inside range below {ch_hi:.6g}", f"SL hit at {sl:.6g}"],
                reasons=[f"Breakout+retest above {ch_hi:.6g}, RVOL={rvol:.2f}x"],
                raw_strength=min(84.0, 58.0 + rvol * 8.0),
            )
        if closes[-2] < ch_lo and highs[-1] >= ch_lo - atr * 0.35 and c < ch_lo and rvol >= p["rvol_min"]:
            lo, hi, sl, tp1, tp2 = _levels("SHORT", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "SHORT", c, lo, hi, sl, tp1, tp2,
                trigger_condition=f"Retest rejected below broken {lb}-bar low ({ch_lo:.6g})",
                invalidation_conditions=[f"Close back inside range above {ch_lo:.6g}", f"SL hit at {sl:.6g}"],
                reasons=[f"Breakdown+retest below {ch_lo:.6g}, RVOL={rvol:.2f}x"],
                raw_strength=min(84.0, 58.0 + rvol * 8.0),
            )
        return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["No confirmed breakout+retest"])


class MeanReversionStrategy(CryptoFuturesStrategy):
    strategy_id = "CF_MEAN_REVERSION"
    family = "MEAN_REVERSION"
    description = "Bollinger Band outer deviation + RSI extreme + weak ADX mean-reversion reclaim."
    supported_timeframes = ("M15", "M30", "H1", "H4")
    eligible_regimes = (FuturesRegime.RANGING, FuturesRegime.LOW_VOLATILITY)
    default_params = {"bb_len": 20, "bb_std": 2.0, "adx_max": 22.0, "rsi_os": 32.0, "rsi_ob": 68.0, "sl_atr": 1.4, "tp1_r": 1.3, "tp2_r": 2.1}

    def evaluate_bars(self, closes, highs, lows, vols, regime=None, params=None, **kw):
        p = {**self.default_params, **(params or {})}
        n = int(p["bb_len"])
        if len(closes) < max(35, n + 5):
            return StrategyEvalResult(self.strategy_id, self.version, "INSUFFICIENT_DATA", reasons=["Need >=35 closed bars"])
        adx = _adx_last(highs, lows, closes, 14) or 25.0
        if adx > float(p["adx_max"]):
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=[f"ADX {adx:.1f} too strong for mean reversion"])
        ma = float(np.mean(closes[-n:]))
        sd = float(np.std(closes[-n:], ddof=0))
        upper = ma + float(p["bb_std"]) * sd
        lower = ma - float(p["bb_std"]) * sd
        rsi = _rsi_last(closes, 14) or 50.0
        atr = _atr_arr(highs, lows, closes, 14)[-1]
        if not np.isfinite(atr) or atr <= 0:
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["ATR unavailable"])
        c = float(closes[-1])
        if lows[-1] <= lower and c > lower and rsi <= p["rsi_os"]:
            lo, hi, sl, tp1, tp2 = _levels("LONG", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "LONG", c, lo, hi, sl, tp1, max(tp2, ma),
                trigger_condition="Wick below lower BB reclaimed inside band with RSI oversold & low ADX",
                invalidation_conditions=["ADX rises above 26", f"SL hit at {sl:.6g}"],
                reasons=[f"Lower BB reclaim ({lower:.6g}), RSI={rsi:.1f}, ADX={adx:.1f}"],
                raw_strength=min(78.0, 52.0 + (p["rsi_os"] - rsi) * 1.2),
            )
        if highs[-1] >= upper and c < upper and rsi >= p["rsi_ob"]:
            lo, hi, sl, tp1, tp2 = _levels("SHORT", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "SHORT", c, lo, hi, sl, tp1, min(tp2, ma),
                trigger_condition="Wick above upper BB rejected inside band with RSI overbought & low ADX",
                invalidation_conditions=["ADX rises above 26", f"SL hit at {sl:.6g}"],
                reasons=[f"Upper BB rejection ({upper:.6g}), RSI={rsi:.1f}, ADX={adx:.1f}"],
                raw_strength=min(78.0, 52.0 + (rsi - p["rsi_ob"]) * 1.2),
            )
        return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["No BB extreme reclaim"])


class VolatilityExpansionStrategy(CryptoFuturesStrategy):
    strategy_id = "CF_VOL_EXPANSION"
    family = "VOLATILITY_EXPANSION"
    description = "ATR compression-to-expansion breakout beyond prior range with directional close."
    supported_timeframes = ("M15", "M30", "H1", "H4")
    eligible_regimes = (FuturesRegime.LOW_VOLATILITY, FuturesRegime.BREAKOUT, FuturesRegime.HIGH_VOLATILITY)
    default_params = {"atr_exp_ratio": 1.35, "range_bars": 12, "sl_atr": 1.5, "tp1_r": 1.8, "tp2_r": 3.0}

    def evaluate_bars(self, closes, highs, lows, vols, regime=None, params=None, **kw):
        p = {**self.default_params, **(params or {})}
        if len(closes) < 55:
            return StrategyEvalResult(self.strategy_id, self.version, "INSUFFICIENT_DATA", reasons=["Need >=55 closed bars"])
        atr_s = _atr_arr(highs, lows, closes, 14)
        cur_atr = float(atr_s[-1])
        base_atr = float(np.nanmean(atr_s[-40:-5]))
        if not np.isfinite(cur_atr) or not np.isfinite(base_atr) or base_atr <= 0:
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["ATR baseline unavailable"])
        ratio = cur_atr / base_atr
        rb = int(p["range_bars"])
        hi = float(np.max(highs[-rb - 1 : -1]))
        lo_r = float(np.min(lows[-rb - 1 : -1]))
        c = float(closes[-1])
        if ratio >= float(p["atr_exp_ratio"]):
            if c > hi:
                lo, hiz, sl, tp1, tp2 = _levels("LONG", c, cur_atr, p["sl_atr"], p["tp1_r"], p["tp2_r"])
                return StrategyEvalResult(
                    self.strategy_id, self.version, "LONG", c, lo, hiz, sl, tp1, tp2,
                    trigger_condition=f"ATR expansion {ratio:.2f}x closing above {rb}-bar high",
                    invalidation_conditions=[f"Close below {hi:.6g}", f"SL hit at {sl:.6g}"],
                    reasons=[f"ATR ratio={ratio:.2f}x >= {p['atr_exp_ratio']}, breakout > {hi:.6g}"],
                    raw_strength=min(86.0, 55.0 + (ratio - 1.0) * 30.0),
                )
            if c < lo_r:
                lo, hiz, sl, tp1, tp2 = _levels("SHORT", c, cur_atr, p["sl_atr"], p["tp1_r"], p["tp2_r"])
                return StrategyEvalResult(
                    self.strategy_id, self.version, "SHORT", c, lo, hiz, sl, tp1, tp2,
                    trigger_condition=f"ATR expansion {ratio:.2f}x closing below {rb}-bar low",
                    invalidation_conditions=[f"Close above {lo_r:.6g}", f"SL hit at {sl:.6g}"],
                    reasons=[f"ATR ratio={ratio:.2f}x >= {p['atr_exp_ratio']}, breakdown < {lo_r:.6g}"],
                    raw_strength=min(86.0, 55.0 + (ratio - 1.0) * 30.0),
                )
        return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=[f"ATR expansion ratio={ratio:.2f}x < {p['atr_exp_ratio']}"])


class PullbackContinuationStrategy(CryptoFuturesStrategy):
    strategy_id = "CF_PULLBACK_CONTINUATION"
    family = "PULLBACK_CONTINUATION"
    description = "Trend pullback into EMA21 value zone with directional rejection candle close."
    supported_timeframes = ("M15", "M30", "H1", "H4")
    eligible_regimes = (
        FuturesRegime.UPTREND, FuturesRegime.STRONG_UPTREND,
        FuturesRegime.DOWNTREND, FuturesRegime.STRONG_DOWNTREND,
    )
    default_params = {"ema_fast": 21, "ema_trend": 50, "sl_atr": 1.5, "tp1_r": 1.6, "tp2_r": 2.6}

    def evaluate_bars(self, closes, highs, lows, vols, regime=None, params=None, **kw):
        p = {**self.default_params, **(params or {})}
        if len(closes) < 60:
            return StrategyEvalResult(self.strategy_id, self.version, "INSUFFICIENT_DATA", reasons=["Need >=60 closed bars"])
        ef = _ema_arr(closes, int(p["ema_fast"]))
        et = _ema_arr(closes, int(p["ema_trend"]))
        atr = _atr_arr(highs, lows, closes, 14)[-1]
        if not np.isfinite(atr) or atr <= 0:
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["ATR unavailable"])
        c = float(closes[-1])
        # Bullish pullback touched EMA21 zone and closed strongly above
        if ef[-1] > et[-1] and lows[-1] <= ef[-1] + atr * 0.25 and lows[-1] >= et[-1] - atr * 0.35 and c > ef[-1] and c > closes[-2]:
            lo, hi, sl, tp1, tp2 = _levels("LONG", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "LONG", c, lo, hi, sl, tp1, tp2,
                trigger_condition="Pullback into EMA21 with bullish continuation close",
                invalidation_conditions=[f"Close below EMA{p['ema_trend']} ({et[-1]:.6g})", f"SL hit at {sl:.6g}"],
                reasons=[f"Uptrend pullback bounce off EMA21 ({ef[-1]:.6g}) above EMA50 ({et[-1]:.6g})"],
                raw_strength=68.0,
            )
        if ef[-1] < et[-1] and highs[-1] >= ef[-1] - atr * 0.25 and highs[-1] <= et[-1] + atr * 0.35 and c < ef[-1] and c < closes[-2]:
            lo, hi, sl, tp1, tp2 = _levels("SHORT", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "SHORT", c, lo, hi, sl, tp1, tp2,
                trigger_condition="Pullback into EMA21 with bearish continuation close",
                invalidation_conditions=[f"Close above EMA{p['ema_trend']} ({et[-1]:.6g})", f"SL hit at {sl:.6g}"],
                reasons=[f"Downtrend pullback rejection at EMA21 ({ef[-1]:.6g}) below EMA50 ({et[-1]:.6g})"],
                raw_strength=68.0,
            )
        return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["No EMA21 pullback setup"])


class RangeTradingStrategy(CryptoFuturesStrategy):
    strategy_id = "CF_RANGE_TRADING"
    family = "RANGE_TRADING"
    description = "Channel support/resistance fade in low-ADX ranging regimes targeting midpoint and opposite bound."
    supported_timeframes = ("M15", "M30", "H1", "H4")
    eligible_regimes = (FuturesRegime.RANGING, FuturesRegime.LOW_VOLATILITY)
    default_params = {"range_len": 30, "adx_max": 20.0, "sl_atr": 1.2, "tp1_r": 1.4, "tp2_r": 2.2}

    def evaluate_bars(self, closes, highs, lows, vols, regime=None, params=None, **kw):
        p = {**self.default_params, **(params or {})}
        rl = int(p["range_len"])
        if len(closes) < max(40, rl + 5):
            return StrategyEvalResult(self.strategy_id, self.version, "INSUFFICIENT_DATA", reasons=["Need >=40 closed bars"])
        adx = _adx_last(highs, lows, closes, 14) or 25.0
        if adx > float(p["adx_max"]):
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=[f"ADX {adx:.1f} > {p['adx_max']} (not ranging)"])
        hi = float(np.max(highs[-rl - 1 : -1]))
        lo_r = float(np.min(lows[-rl - 1 : -1]))
        span = hi - lo_r
        if span <= 0:
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["Flat zero-span range"])
        c = float(closes[-1])
        pos = (c - lo_r) / span
        atr = _atr_arr(highs, lows, closes, 14)[-1]
        if not np.isfinite(atr) or atr <= 0:
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["ATR unavailable"])
        if pos <= 0.18 and c > closes[-2]:
            lo, hiz, sl, tp1, tp2 = _levels("LONG", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "LONG", c, lo, hiz, sl, tp1, tp2,
                trigger_condition="Bounce from lower 18% of 30-bar range",
                invalidation_conditions=[f"Range breakdown close below {lo_r:.6g}", f"SL hit at {sl:.6g}"],
                reasons=[f"Range pos={pos:.2f}, ADX={adx:.1f}, support={lo_r:.6g}"],
                raw_strength=62.0,
            )
        if pos >= 0.82 and c < closes[-2]:
            lo, hiz, sl, tp1, tp2 = _levels("SHORT", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "SHORT", c, lo, hiz, sl, tp1, tp2,
                trigger_condition="Rejection from upper 18% of 30-bar range",
                invalidation_conditions=[f"Range breakout close above {hi:.6g}", f"SL hit at {sl:.6g}"],
                reasons=[f"Range pos={pos:.2f}, ADX={adx:.1f}, resistance={hi:.6g}"],
                raw_strength=62.0,
            )
        return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=[f"Mid-range (pos={pos:.2f})"])


class FundingBasisMeanRevStrategy(CryptoFuturesStrategy):
    strategy_id = "CF_FUNDING_BASIS_MEAN_REV"
    family = "FUNDING_BASIS"
    description = "Contrarian crowding signal requiring extreme funding z-score + mark/index basis divergence."
    supported_timeframes = ("M15", "H1", "H4")
    eligible_regimes = (FuturesRegime.RANGING, FuturesRegime.HIGH_VOLATILITY, FuturesRegime.REVERSAL)
    requires_derivatives = True
    default_params = {"funding_z": 2.0, "basis_bps": 12.0, "sl_atr": 1.8, "tp1_r": 1.5, "tp2_r": 2.5}

    def evaluate_bars(self, closes, highs, lows, vols, regime=None, params=None, *, derivatives=None, **kw):
        p = {**self.default_params, **(params or {})}
        if derivatives is None or derivatives.funding_z_score is None or derivatives.basis_bps is None:
            return StrategyEvalResult(
                self.strategy_id, self.version, "INSUFFICIENT_DATA",
                reasons=["Requires live funding history z-score and mark/index basis (unavailable in OHLCV-only mode)."],
            )
        atr = _atr_arr(highs, lows, closes, 14)[-1]
        if not np.isfinite(atr) or atr <= 0:
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["ATR unavailable"])
        c = float(closes[-1])
        fz = derivatives.funding_z_score
        bb = derivatives.basis_bps
        if fz >= p["funding_z"] and bb >= p["basis_bps"]:
            lo, hi, sl, tp1, tp2 = _levels("SHORT", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "SHORT", c, lo, hi, sl, tp1, tp2,
                trigger_condition=f"Crowded long funding z={fz:.2f} & basis={bb:.1f} bps",
                invalidation_conditions=["Funding normalizes below z=0.5", f"SL hit at {sl:.6g}"],
                reasons=[f"Extreme positive funding z={fz:.2f}, rich basis={bb:.1f} bps"],
                raw_strength=min(80.0, 52.0 + abs(fz) * 8.0),
            )
        if fz <= -p["funding_z"] and bb <= -p["basis_bps"]:
            lo, hi, sl, tp1, tp2 = _levels("LONG", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "LONG", c, lo, hi, sl, tp1, tp2,
                trigger_condition=f"Crowded short funding z={fz:.2f} & basis={bb:.1f} bps",
                invalidation_conditions=["Funding normalizes above z=-0.5", f"SL hit at {sl:.6g}"],
                reasons=[f"Extreme negative funding z={fz:.2f}, deep discount basis={bb:.1f} bps"],
                raw_strength=min(80.0, 52.0 + abs(fz) * 8.0),
            )
        return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=[f"Funding z={fz:.2f}, basis={bb:.1f} bps (not extreme)"])


class OrderFlowConfirmationStrategy(CryptoFuturesStrategy):
    strategy_id = "CF_ORDERFLOW_CONFIRMATION"
    family = "ORDER_FLOW"
    description = "Confirms directional entry using L2 order-book imbalance, aggTrade aggressor flow & taker ratio."
    supported_timeframes = ("M1", "M5", "M15", "M30", "H1")
    eligible_regimes = (
        FuturesRegime.UPTREND, FuturesRegime.STRONG_UPTREND,
        FuturesRegime.DOWNTREND, FuturesRegime.STRONG_DOWNTREND, FuturesRegime.REVERSAL,
    )
    requires_orderflow = True
    default_params = {"ob_imb": 0.25, "agg_imb": 0.20, "sl_atr": 1.5, "tp1_r": 1.5, "tp2_r": 2.4}

    def evaluate_bars(self, closes, highs, lows, vols, regime=None, params=None, *, derivatives=None, **kw):
        p = {**self.default_params, **(params or {})}
        if derivatives is None or derivatives.orderbook_imbalance is None or derivatives.agg_trade_imbalance is None:
            return StrategyEvalResult(
                self.strategy_id, self.version, "INSUFFICIENT_DATA",
                reasons=["Requires live L2 orderbook and aggTrades imbalance (unavailable in OHLCV-only mode)."],
            )
        atr = _atr_arr(highs, lows, closes, 14)[-1]
        if not np.isfinite(atr) or atr <= 0:
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["ATR unavailable"])
        c = float(closes[-1])
        obi = derivatives.orderbook_imbalance
        ai = derivatives.agg_trade_imbalance
        taker = derivatives.taker_buy_sell_ratio or 1.0
        if obi >= p["ob_imb"] and ai >= p["agg_imb"] and taker >= 1.08:
            lo, hi, sl, tp1, tp2 = _levels("LONG", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "LONG", c, lo, hi, sl, tp1, tp2,
                trigger_condition="Aligned bid-heavy L2 book + aggressive buy flow + taker>1.08",
                invalidation_conditions=["Orderbook/aggTrade imbalance flips negative", f"SL hit at {sl:.6g}"],
                reasons=[f"OB imb={obi:+.2f}, agg imb={ai:+.2f}, taker={taker:.2f}"],
                raw_strength=min(82.0, 52.0 + (obi + ai) * 28.0),
            )
        if obi <= -p["ob_imb"] and ai <= -p["agg_imb"] and taker <= 0.92:
            lo, hi, sl, tp1, tp2 = _levels("SHORT", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "SHORT", c, lo, hi, sl, tp1, tp2,
                trigger_condition="Aligned ask-heavy L2 book + aggressive sell flow + taker<0.92",
                invalidation_conditions=["Orderbook/aggTrade imbalance flips positive", f"SL hit at {sl:.6g}"],
                reasons=[f"OB imb={obi:+.2f}, agg imb={ai:+.2f}, taker={taker:.2f}"],
                raw_strength=min(82.0, 52.0 + (abs(obi) + abs(ai)) * 28.0),
            )
        return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=[f"Order-flow mixed (OB={obi:+.2f}, agg={ai:+.2f}, taker={taker:.2f})"])


class MTFConfluenceStrategy(CryptoFuturesStrategy):
    strategy_id = "CF_MTF_CONFLUENCE"
    family = "MTF_CONFLUENCE"
    description = "Top-down HTF/ITF/LTF alignment confirmed by closed-bar SMC structure (BOS/CHoCH/sweep) and momentum."
    supported_timeframes = ("M15", "M30", "H1", "H4")
    eligible_regimes = (
        FuturesRegime.STRONG_UPTREND, FuturesRegime.UPTREND,
        FuturesRegime.STRONG_DOWNTREND, FuturesRegime.DOWNTREND,
        FuturesRegime.BREAKOUT, FuturesRegime.REVERSAL,
    )
    default_params = {"sl_atr": 1.6, "tp1_r": 1.6, "tp2_r": 2.8}

    def evaluate_bars(self, closes, highs, lows, vols, regime=None, params=None, *, mtf=None, snap=None, **kw):
        p = {**self.default_params, **(params or {})}
        if mtf is None:
            return StrategyEvalResult(
                self.strategy_id, self.version, "INSUFFICIENT_DATA",
                reasons=["Requires multi-timeframe snapshot context (not available in single-TF OHLCV loop)."],
            )
        atr = _atr_arr(highs, lows, closes, 14)[-1]
        if not np.isfinite(atr) or atr <= 0:
            return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=["ATR unavailable"])
        c = float(closes[-1])
        smc = snap.smc_summary if snap else {}
        if mtf.overall_alignment == "BULLISH_ALIGNED" and mtf.entry_trigger_ready and not mtf.conflicting:
            lo, hi, sl, tp1, tp2 = _levels("LONG", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "LONG", c, lo, hi, sl, tp1, tp2,
                trigger_condition="HTF/ITF/LTF bullish alignment + non-conflicting LTF trigger",
                invalidation_conditions=["LTF or ITF flips BEARISH", f"SL hit at {sl:.6g}"],
                reasons=[mtf.entry_trigger_note, f"SMC structure={smc.get('external_trend', 'N/A')}"],
                raw_strength=min(84.0, 56.0 + (mtf.aligned_count / max(1, mtf.evaluated_count)) * 28.0),
            )
        if mtf.overall_alignment == "BEARISH_ALIGNED" and mtf.entry_trigger_ready and not mtf.conflicting:
            lo, hi, sl, tp1, tp2 = _levels("SHORT", c, float(atr), p["sl_atr"], p["tp1_r"], p["tp2_r"])
            return StrategyEvalResult(
                self.strategy_id, self.version, "SHORT", c, lo, hi, sl, tp1, tp2,
                trigger_condition="HTF/ITF/LTF bearish alignment + non-conflicting LTF trigger",
                invalidation_conditions=["LTF or ITF flips BULLISH", f"SL hit at {sl:.6g}"],
                reasons=[mtf.entry_trigger_note, f"SMC structure={smc.get('external_trend', 'N/A')}"],
                raw_strength=min(84.0, 56.0 + (mtf.aligned_count / max(1, mtf.evaluated_count)) * 28.0),
            )
        return StrategyEvalResult(self.strategy_id, self.version, "WAIT", reasons=[mtf.entry_trigger_note or "MTF not aligned"])


STRATEGY_REGISTRY: dict[str, CryptoFuturesStrategy] = {
    s.strategy_id: s
    for s in (
        TrendFollowingStrategy(),
        MomentumStrategy(),
        BreakoutRetestStrategy(),
        MeanReversionStrategy(),
        VolatilityExpansionStrategy(),
        PullbackContinuationStrategy(),
        RangeTradingStrategy(),
        FundingBasisMeanRevStrategy(),
        OrderFlowConfirmationStrategy(),
        MTFConfluenceStrategy(),
    )
}

# Phase 18.2 §12: Versioned v2.0.0 research parameter sets aligned with authoritative min_reward_risk >= 1.80.
# Original v1.0.0 strategies in STRATEGY_REGISTRY remain UNMODIFIED so historical signals/validations are never altered.
STRATEGY_V2_RESEARCH_PARAMS: dict[str, dict[str, Any]] = {
    "CF_TREND_FOLLOWING": {"ema_fast": 21, "ema_slow": 55, "adx_min": 24.0, "sl_atr": 1.6, "tp1_r": 1.85, "tp2_r": 3.0},
    "CF_MOMENTUM": {"roc_len": 10, "rvol_min": 1.25, "sl_atr": 1.5, "tp1_r": 1.85, "tp2_r": 3.0},
    "CF_BREAKOUT_RETEST": {"lookback": 20, "rvol_min": 1.3, "sl_atr": 1.4, "tp1_r": 1.9, "tp2_r": 3.2},
    "CF_MEAN_REVERSION": {"bb_len": 20, "bb_std": 2.2, "adx_max": 20.0, "rsi_os": 30.0, "rsi_ob": 70.0, "sl_atr": 1.3, "tp1_r": 1.85, "tp2_r": 2.8},
    "CF_VOL_EXPANSION": {"atr_exp_ratio": 1.4, "range_bars": 12, "sl_atr": 1.45, "tp1_r": 1.9, "tp2_r": 3.2},
    "CF_PULLBACK_CONTINUATION": {"ema_fast": 21, "ema_trend": 50, "sl_atr": 1.35, "tp1_r": 1.85, "tp2_r": 3.0},
    "CF_RANGE_TRADING": {"range_len": 30, "adx_max": 18.0, "sl_atr": 1.15, "tp1_r": 1.85, "tp2_r": 2.8},
    "CF_FUNDING_BASIS_MEAN_REV": {"funding_z": 2.2, "basis_bps": 14.0, "sl_atr": 1.6, "tp1_r": 1.85, "tp2_r": 3.0},
    "CF_ORDERFLOW_CONFIRMATION": {"ob_imb": 0.28, "agg_imb": 0.22, "sl_atr": 1.4, "tp1_r": 1.85, "tp2_r": 2.9},
    "CF_MTF_CONFLUENCE": {"sl_atr": 1.45, "tp1_r": 1.85, "tp2_r": 3.0},
}

"""Phase 19.1 Advanced Causal Market Intelligence for Binance USD-M Perpetual Futures.

Strictly causal (zero look-ahead, zero repainting). Reuses existing FuturesCandle
and precompute_causal_features() without duplicating strategy or execution engines:
1. 13-State Causal Market Regime Classifier (with confidence, supporting/contradicting obs).
2. Objective Causal False-Breakout Detector (with precision/recall/expectancy evaluation).
3. Non-Repainting SMC & Liquidity Sweep Detector (pivot confirmed ONLY after lag bars close).
4. Derivatives & Funding/OI Regime Analyzer (honest NOT_TESTED_NEEDS_DERIVATIVES fallback).
5. Market-Wide Crypto Breadth & Relative Strength from Stage A bulk screen.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np

from app.crypto_futures.fast_backtester import precompute_causal_features
from app.crypto_futures.models import FuturesCandle

REGIME_MODEL_VERSION = "cf-regime-v2.0.0-causal"

REGIME_STRATEGY_MAP: dict[str, tuple[list[str], list[str]]] = {
    "STRONG_BULLISH_TREND": (["CF_TREND_FOLLOWING", "CF_PULLBACK_CONTINUATION", "CF_MOMENTUM"], ["CF_RANGE_TRADING", "CF_MEAN_REVERSION"]),
    "WEAK_BULLISH_TREND": (["CF_PULLBACK_CONTINUATION", "CF_BREAKOUT_RETEST"], ["CF_VOL_EXPANSION"]),
    "STRONG_BEARISH_TREND": (["CF_TREND_FOLLOWING", "CF_PULLBACK_CONTINUATION", "CF_MOMENTUM"], ["CF_RANGE_TRADING", "CF_MEAN_REVERSION"]),
    "WEAK_BEARISH_TREND": (["CF_PULLBACK_CONTINUATION", "CF_BREAKOUT_RETEST"], ["CF_VOL_EXPANSION"]),
    "SIDEWAYS_ACCUMULATION": (["CF_RANGE_TRADING", "CF_MEAN_REVERSION"], ["CF_MOMENTUM"]),
    "SIDEWAYS_DISTRIBUTION": (["CF_RANGE_TRADING", "CF_MEAN_REVERSION"], ["CF_MOMENTUM"]),
    "LOW_VOL_CONSOLIDATION": (["CF_VOL_EXPANSION", "CF_BREAKOUT_RETEST"], ["CF_MOMENTUM"]),
    "HIGH_VOL_EXPANSION": (["CF_VOL_EXPANSION", "CF_BREAKOUT_RETEST", "CF_MOMENTUM"], ["CF_RANGE_TRADING"]),
    "BREAKOUT_ENVIRONMENT": (["CF_BREAKOUT_RETEST", "CF_VOL_EXPANSION"], ["CF_RANGE_TRADING"]),
    "MEAN_REVERSION_ENVIRONMENT": (["CF_MEAN_REVERSION", "CF_RANGE_TRADING"], ["CF_TREND_FOLLOWING"]),
    "LIQUIDITY_REVERSAL_ENVIRONMENT": (["CF_MEAN_REVERSION"], ["CF_BREAKOUT_RETEST", "CF_MOMENTUM"]),
    "EXTREME_VOLATILITY": ([], ["CF_TREND_FOLLOWING", "CF_MOMENTUM", "CF_BREAKOUT_RETEST", "CF_MEAN_REVERSION", "CF_RANGE_TRADING"]),
    "UNCERTAIN": ([], ["CF_TREND_FOLLOWING", "CF_MOMENTUM", "CF_BREAKOUT_RETEST"]),
}


def classify_regime_v2(
    candles: list[FuturesCandle],
    idx: int | None = None,
    *,
    feats: dict[str, np.ndarray] | None = None,
    btc_return_24: float | None = None,
    oi_change_pct: float | None = None,
    funding_rate: float | None = None,
) -> dict[str, Any]:
    """Strictly causal 13-state market regime classification at closed bar `idx`."""
    n = len(candles)
    i = (n - 1) if idx is None else idx
    ts_iso = candles[i].timestamp_utc if 0 <= i < n else datetime.now(UTC).isoformat()
    if n < 60 or i < 55:
        return {
            "regime": "UNCERTAIN",
            "confidence": 0.0,
            "supporting_observations": [],
            "contradicting_observations": [f"Insufficient causal history ({i + 1} bars < 60)"],
            "applicable_strategies": [],
            "blocked_strategies": REGIME_STRATEGY_MAP["UNCERTAIN"][1],
            "timestamp_utc": ts_iso,
            "model_version": REGIME_MODEL_VERSION,
        }

    f = feats if feats is not None else precompute_causal_features(candles)
    closes = f["closes"]
    highs = f["highs"]
    lows = f["lows"]
    vols = f["vols"]
    ema21 = f["ema21"]
    ema50 = f["ema50"]
    adx14 = f["adx14"]
    atr14 = f["atr14"]
    vol_ma20 = f["vol_ma20_prev"]

    c = float(closes[i])
    e21 = float(ema21[i])
    e50 = float(ema50[i])
    e21_prev = float(ema21[max(0, i - 5)])
    adx = float(adx14[i]) if np.isfinite(adx14[i]) else 0.0
    atr = float(atr14[i]) if np.isfinite(atr14[i]) else 0.0
    atr_pct = (atr / c * 100.0) if c > 0 else 0.0
    slope_pct = ((e21 - e21_prev) / max(abs(e21_prev), 1e-12)) * 100.0
    rvol = float(vols[i] / max(vol_ma20[i], 1e-12)) if np.isfinite(vol_ma20[i]) and vol_ma20[i] > 0 else 1.0

    # Causal ATR percentile over trailing 100 closed bars
    win_lo = max(14, i - 100)
    atr_win = atr14[win_lo : i + 1]
    atr_win = atr_win[np.isfinite(atr_win)]
    atr_pctl = float(np.mean(atr_win <= atr) * 100.0) if len(atr_win) >= 20 else 50.0

    # Range compression check (20-bar high-low span vs 60-bar span)
    hi20 = float(np.max(highs[max(0, i - 20) : i]))
    lo20 = float(np.min(lows[max(0, i - 20) : i]))
    hi60 = float(np.max(highs[max(0, i - 60) : i]))
    lo60 = float(np.min(lows[max(0, i - 60) : i]))
    comp = (hi20 - lo20) / max(hi60 - lo60, 1e-12)

    # Rejection wick ratio on closed bar i
    rng = max(float(highs[i] - lows[i]), 1e-12)
    body = abs(float(closes[i] - candles[i].open))
    wick_ratio = (rng - body) / rng

    support: list[str] = []
    contra: list[str] = []
    regime = "UNCERTAIN"
    conf = 0.40

    if atr_pctl >= 97.0 and rvol >= 2.2:
        regime = "EXTREME_VOLATILITY"
        conf = min(0.95, 0.65 + (atr_pctl - 95.0) * 0.04)
        support.append(f"ATR percentile extreme ({atr_pctl:.1f}th), RVOL={rvol:.2f}x")
    elif wick_ratio >= 0.72 and rvol >= 1.5 and (float(highs[i]) > hi20 or float(lows[i]) < lo20) and (lo20 <= c <= hi20):
        regime = "LIQUIDITY_REVERSAL_ENVIRONMENT"
        conf = 0.68
        support.append(f"Swept 20-bar extreme and closed inside with wick={wick_ratio:.2f}, RVOL={rvol:.2f}x")
    elif (c > hi20 or c < lo20) and rvol >= 1.25 and atr_pctl >= 55.0:
        regime = "BREAKOUT_ENVIRONMENT"
        conf = min(0.88, 0.62 + (rvol - 1.25) * 0.12)
        support.append(f"Closed beyond 20-bar range with RVOL={rvol:.2f}x, ATR pctl={atr_pctl:.0f}")
    elif atr_pctl >= 80.0 and rvol >= 1.15:
        regime = "HIGH_VOL_EXPANSION"
        conf = 0.70
        support.append(f"Elevated volatility (ATR pctl={atr_pctl:.0f}, {atr_pct:.2f}%), RVOL={rvol:.2f}x")
    elif atr_pctl <= 20.0 and comp <= 0.48:
        regime = "LOW_VOL_CONSOLIDATION"
        conf = 0.72
        support.append(f"Compressed volatility (ATR pctl={atr_pctl:.0f}, compression={comp:.2f})")
    elif e21 > e50 and slope_pct > 0.08:
        if adx >= 25.0 and c > e21:
            regime = "STRONG_BULLISH_TREND"
            conf = min(0.92, 0.62 + (adx - 25.0) * 0.012)
            support.append(f"EMA21>EMA50, slope={slope_pct:.2f}%, ADX={adx:.1f}")
        else:
            regime = "WEAK_BULLISH_TREND"
            conf = 0.58
            support.append(f"EMA21>EMA50, moderate slope={slope_pct:.2f}%, ADX={adx:.1f}")
            if adx < 18.0:
                contra.append(f"Weak ADX ({adx:.1f})")
    elif e21 < e50 and slope_pct < -0.08:
        if adx >= 25.0 and c < e21:
            regime = "STRONG_BEARISH_TREND"
            conf = min(0.92, 0.62 + (adx - 25.0) * 0.012)
            support.append(f"EMA21<EMA50, slope={slope_pct:.2f}%, ADX={adx:.1f}")
        else:
            regime = "WEAK_BEARISH_TREND"
            conf = 0.58
            support.append(f"EMA21<EMA50, moderate slope={slope_pct:.2f}%, ADX={adx:.1f}")
            if adx < 18.0:
                contra.append(f"Weak ADX ({adx:.1f})")
    elif adx < 18.0:
        if abs(slope_pct) <= 0.04 and atr_pctl <= 55.0:
            regime = "MEAN_REVERSION_ENVIRONMENT"
            conf = 0.64
            support.append(f"Low ADX ({adx:.1f}), flat EMA slope ({slope_pct:.3f}%), ATR pctl={atr_pctl:.0f}")
        elif c >= (hi20 + lo20) / 2.0:
            regime = "SIDEWAYS_DISTRIBUTION"
            conf = 0.55
            support.append(f"Range upper half with weak ADX ({adx:.1f})")
        else:
            regime = "SIDEWAYS_ACCUMULATION"
            conf = 0.55
            support.append(f"Range lower half with weak ADX ({adx:.1f})")
    else:
        regime = "UNCERTAIN"
        conf = 0.35
        contra.append(f"Mixed trend/volatility signals (ADX={adx:.1f}, slope={slope_pct:.2f}%, ATR pctl={atr_pctl:.0f})")

    if btc_return_24 is not None:
        if "BULLISH" in regime and btc_return_24 < -2.0:
            contra.append(f"BTC 24-bar return negative ({btc_return_24:.2f}%)")
            conf = max(0.25, conf - 0.12)
        elif "BEARISH" in regime and btc_return_24 > 2.0:
            contra.append(f"BTC 24-bar return positive ({btc_return_24:.2f}%)")
            conf = max(0.25, conf - 0.12)
    if funding_rate is not None and abs(funding_rate) > 0.0008:
        contra.append(f"Elevated funding rate ({funding_rate * 100:.4f}%)")
    if oi_change_pct is not None:
        support.append(f"OI delta={oi_change_pct:+.2f}%")

    app_s, blk_s = REGIME_STRATEGY_MAP.get(regime, ([], []))
    return {
        "regime": regime,
        "confidence": round(conf, 3),
        "adx14": round(adx, 2),
        "atr_pct": round(atr_pct, 3),
        "atr_percentile": round(atr_pctl, 1),
        "rvol": round(rvol, 2),
        "range_compression": round(comp, 3),
        "supporting_observations": support,
        "contradicting_observations": contra,
        "applicable_strategies": app_s,
        "blocked_strategies": blk_s,
        "timestamp_utc": ts_iso,
        "model_version": REGIME_MODEL_VERSION,
    }


def detect_false_breakouts(
    candles: list[FuturesCandle],
    *,
    lookback: int = 20,
    horizon: int = 6,
    min_rvol: float = 1.10,
    max_wick_ratio: float = 0.55,
    max_ext_atr: float = 2.2,
) -> dict[str, Any]:
    """Causal false-breakout detection + empirical precision/recall evaluation."""
    n = len(candles)
    if n < lookback + horizon + 20:
        return {"breakouts_total": 0, "status": "INSUFFICIENT_SAMPLE"}

    f = precompute_causal_features(candles)
    highs, lows, closes, opens, vols = f["highs"], f["lows"], f["closes"], f["opens"], f["vols"]
    atr14, vol_ma20 = f["atr14"], f["vol_ma20_prev"]

    tp = fp = fn = tn = 0
    flagged_returns: list[float] = []
    passed_returns: list[float] = []
    all_returns: list[float] = []
    recent_events: list[dict[str, Any]] = []

    for i in range(max(lookback + 1, 22), n - horizon - 1):
        hi_prev = float(np.max(highs[i - lookback : i]))
        lo_prev = float(np.min(lows[i - lookback : i]))
        c = float(closes[i])
        atr = float(atr14[i]) if np.isfinite(atr14[i]) and atr14[i] > 0 else 0.0
        if atr <= 0:
            continue

        direction = 0
        if c > hi_prev:
            direction = 1
        elif c < lo_prev:
            direction = -1
        if direction == 0:
            continue

        rvol = float(vols[i] / max(vol_ma20[i], 1e-12)) if np.isfinite(vol_ma20[i]) and vol_ma20[i] > 0 else 1.0
        rng = max(float(highs[i] - lows[i]), 1e-12)
        if direction == 1:
            opp_wick = float(highs[i] - max(c, opens[i])) / rng
            ext_atr = (c - hi_prev) / atr
        else:
            opp_wick = float(min(c, opens[i]) - lows[i]) / rng
            ext_atr = (lo_prev - c) / atr

        reasons: list[str] = []
        if rvol < min_rvol:
            reasons.append("LOW_RVOL")
        if opp_wick > max_wick_ratio:
            reasons.append("LONG_REJECTION_WICK")
        if ext_atr > max_ext_atr:
            reasons.append("EXCESSIVE_EXTENSION")
        flagged_false = len(reasons) > 0

        # Ground truth strictly for evaluation (next-bar open entry -> horizon close R)
        entry = float(opens[i + 1])
        exit_px = float(closes[i + horizon])
        ret_r = ((exit_px - entry) * direction) / atr
        actual_false = ret_r < 0.0

        all_returns.append(ret_r)
        if flagged_false:
            flagged_returns.append(ret_r)
            if actual_false:
                tp += 1
            else:
                fp += 1
        else:
            passed_returns.append(ret_r)
            if actual_false:
                fn += 1
            else:
                tn += 1

        if i >= n - horizon - 35:
            recent_events.append({
                "timestamp_utc": candles[i].timestamp_utc,
                "direction": "LONG" if direction == 1 else "SHORT",
                "flagged_false": flagged_false,
                "reasons": reasons,
                "rvol": round(rvol, 2),
                "opp_wick_ratio": round(opp_wick, 2),
                "ext_atr": round(ext_atr, 2),
            })

    total = tp + fp + fn + tn
    precision = (tp / (tp + fp)) if (tp + fp) > 0 else None
    recall = (tp / (tp + fn)) if (tp + fn) > 0 else None
    base_exp = float(np.mean(all_returns)) if all_returns else 0.0
    filt_exp = float(np.mean(passed_returns)) if passed_returns else 0.0

    return {
        "status": "EVALUATED",
        "breakouts_total": total,
        "flagged_false_count": tp + fp,
        "passed_count": fn + tn,
        "losers_prevented_tp": tp,
        "winners_rejected_fp": fp,
        "precision": round(precision, 4) if precision is not None else None,
        "recall": round(recall, 4) if recall is not None else None,
        "baseline_mean_r": round(base_exp, 4),
        "filtered_mean_r": round(filt_exp, 4),
        "expectancy_delta_r": round(filt_exp - base_exp, 4),
        "trade_freq_retained_pct": round(((fn + tn) / total * 100.0), 2) if total > 0 else 0.0,
        "recent_events": recent_events[-10:],
    }


def detect_smc_structures(
    candles: list[FuturesCandle],
    *,
    pivot_lag: int = 3,
    eq_tol_pct: float = 0.0015,
) -> dict[str, Any]:
    """Non-repainting causal SMC/liquidity detection (pivots confirmed ONLY after `pivot_lag` bars)."""
    n = len(candles)
    if n < 30:
        return {"status": "INSUFFICIENT_SAMPLE", "structures": []}

    highs = np.array([c.high for c in candles], dtype=np.float64)
    lows = np.array([c.low for c in candles], dtype=np.float64)
    closes = np.array([c.close for c in candles], dtype=np.float64)

    confirmed_highs: list[tuple[int, float]] = []
    confirmed_lows: list[tuple[int, float]] = []
    structures: list[dict[str, Any]] = []

    # Strictly causal: at bar `conf_i`, we ONLY inspect candidate pivot `p = conf_i - pivot_lag`
    start = max(pivot_lag * 2, n - 180)
    for conf_i in range(start, n):
        p = conf_i - pivot_lag
        if p < pivot_lag:
            continue
        win_h = highs[p - pivot_lag : conf_i + 1]
        win_l = lows[p - pivot_lag : conf_i + 1]
        if highs[p] >= float(np.max(win_h)):
            lvl = float(highs[p])
            if confirmed_highs and abs(lvl - confirmed_highs[-1][1]) / max(lvl, 1e-12) <= eq_tol_pct:
                structures.append({
                    "type": "EQUAL_HIGHS",
                    "price": round(lvl, 6),
                    "pivot_ts": candles[p].timestamp_utc,
                    "confirmed_ts": candles[conf_i].timestamp_utc,
                    "rule": f"lag={pivot_lag},tol={eq_tol_pct}",
                })
            confirmed_highs.append((conf_i, lvl))
        if lows[p] <= float(np.min(win_l)):
            lvl = float(lows[p])
            if confirmed_lows and abs(lvl - confirmed_lows[-1][1]) / max(lvl, 1e-12) <= eq_tol_pct:
                structures.append({
                    "type": "EQUAL_LOWS",
                    "price": round(lvl, 6),
                    "pivot_ts": candles[p].timestamp_utc,
                    "confirmed_ts": candles[conf_i].timestamp_utc,
                    "rule": f"lag={pivot_lag},tol={eq_tol_pct}",
                })
            confirmed_lows.append((conf_i, lvl))

        # Causal liquidity sweep & BOS check on closed bar `conf_i`
        c = float(closes[conf_i])
        if confirmed_highs:
            last_sh = confirmed_highs[-1][1]
            if highs[conf_i] > last_sh and c < last_sh:
                structures.append({
                    "type": "BEARISH_LIQUIDITY_SWEEP",
                    "price": round(last_sh, 6),
                    "pivot_ts": candles[p].timestamp_utc,
                    "confirmed_ts": candles[conf_i].timestamp_utc,
                    "rule": "high>confirmed_swing_high & close<swing_high",
                })
            elif c > last_sh:
                structures.append({
                    "type": "BULLISH_BOS",
                    "price": round(last_sh, 6),
                    "pivot_ts": candles[p].timestamp_utc,
                    "confirmed_ts": candles[conf_i].timestamp_utc,
                    "rule": "close>confirmed_swing_high",
                })
        if confirmed_lows:
            last_sl = confirmed_lows[-1][1]
            if lows[conf_i] < last_sl and c > last_sl:
                structures.append({
                    "type": "BULLISH_LIQUIDITY_SWEEP",
                    "price": round(last_sl, 6),
                    "pivot_ts": candles[p].timestamp_utc,
                    "confirmed_ts": candles[conf_i].timestamp_utc,
                    "rule": "low<confirmed_swing_low & close>swing_low",
                })
            elif c < last_sl:
                structures.append({
                    "type": "BEARISH_BOS",
                    "price": round(last_sl, 6),
                    "pivot_ts": candles[p].timestamp_utc,
                    "confirmed_ts": candles[conf_i].timestamp_utc,
                    "rule": "close<confirmed_swing_low",
                })

        # Causal 3-bar Fair Value Gap (FVG)
        if conf_i >= 2:
            if lows[conf_i] > highs[conf_i - 2]:
                structures.append({
                    "type": "BULLISH_FVG",
                    "price": round((float(highs[conf_i - 2]) + float(lows[conf_i])) / 2.0, 6),
                    "pivot_ts": candles[conf_i - 2].timestamp_utc,
                    "confirmed_ts": candles[conf_i].timestamp_utc,
                    "rule": "low[i]>high[i-2]",
                })
            elif highs[conf_i] < lows[conf_i - 2]:
                structures.append({
                    "type": "BEARISH_FVG",
                    "price": round((float(highs[conf_i]) + float(lows[conf_i - 2])) / 2.0, 6),
                    "pivot_ts": candles[conf_i - 2].timestamp_utc,
                    "confirmed_ts": candles[conf_i].timestamp_utc,
                    "rule": "high[i]<low[i-2]",
                })

    counts: dict[str, int] = {}
    for s in structures:
        counts[s["type"]] = counts.get(s["type"], 0) + 1
    return {
        "status": "CAUSAL_NON_REPAINTING",
        "pivot_lag_bars": pivot_lag,
        "total_detected": len(structures),
        "counts": counts,
        "recent": structures[-15:],
    }


def analyze_derivatives_context(
    *,
    funding_rates: list[float],
    oi_values: list[float],
    price_change_pct: float | None = None,
    mark_price: float | None = None,
    index_price: float | None = None,
) -> dict[str, Any]:
    """Derivatives context with honest NOT_TESTED_NEEDS_DERIVATIVES fallback."""
    if len(funding_rates) < 10 or len(oi_values) < 2:
        return {
            "status": "NOT_TESTED_NEEDS_DERIVATIVES",
            "funding_samples": len(funding_rates),
            "oi_samples": len(oi_values),
            "note": "Prospective collection active; insufficient historical depth for statistical validation.",
        }
    fr_arr = np.array(funding_rates, dtype=np.float64)
    cur_fr = float(fr_arr[-1])
    fr_pctl = float(np.mean(fr_arr <= cur_fr) * 100.0)
    oi_chg = ((float(oi_values[-1]) - float(oi_values[-2])) / max(abs(float(oi_values[-2])), 1e-12)) * 100.0

    quadrant = "NEUTRAL"
    if price_change_pct is not None:
        if price_change_pct > 0 and oi_chg > 0:
            quadrant = "PRICE_UP_OI_UP"
        elif price_change_pct > 0 and oi_chg < 0:
            quadrant = "PRICE_UP_OI_DOWN"
        elif price_change_pct < 0 and oi_chg > 0:
            quadrant = "PRICE_DOWN_OI_UP"
        elif price_change_pct < 0 and oi_chg < 0:
            quadrant = "PRICE_DOWN_OI_DOWN"

    basis_bps = None
    if mark_price and index_price and index_price > 0:
        basis_bps = round(((mark_price - index_price) / index_price) * 10000.0, 2)

    return {
        "status": "AVAILABLE_RESEARCH_ONLY",
        "funding_samples": len(funding_rates),
        "oi_samples": len(oi_values),
        "current_funding_rate": round(cur_fr, 8),
        "funding_percentile": round(fr_pctl, 1),
        "oi_change_pct": round(oi_chg, 3),
        "price_oi_quadrant": quadrant,
        "basis_bps": basis_bps,
        "caveat": "Research context only; validate against subsequent outcomes before execution gating.",
    }


def compute_market_breadth(screen_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute market-wide Crypto Futures breadth & relative strength from Stage A screen."""
    if not screen_rows:
        return {"status": "UNAVAILABLE", "coverage_count": 0}

    changes = [float(r.get("price_change_24h_pct") or 0.0) for r in screen_rows]
    fundings = [float(r["funding_rate"]) for r in screen_rows if r.get("funding_rate") is not None]
    adv = sum(1 for c in changes if c > 0)
    dec = sum(1 for c in changes if c < 0)
    flat = len(changes) - adv - dec
    adv_pct = round(adv / max(len(changes), 1) * 100.0, 2)
    med_chg = round(float(np.median(changes)), 3)

    btc_row = next((r for r in screen_rows if str(r.get("symbol")).upper() == "BTCUSDT"), None)
    eth_row = next((r for r in screen_rows if str(r.get("symbol")).upper() == "ETHUSDT"), None)
    btc_chg = float(btc_row["price_change_24h_pct"]) if btc_row else 0.0
    eth_chg = float(eth_row["price_change_24h_pct"]) if eth_row else 0.0

    # Relative strength vs BTC (top 5 & bottom 5 liquid contracts)
    liquid = [r for r in screen_rows if float(r.get("quote_volume_24h") or 0.0) >= 5_000_000] or screen_rows
    rs_list = sorted(
        [
            {
                "symbol": str(r["symbol"]).upper(),
                "change_24h_pct": round(float(r.get("price_change_24h_pct") or 0.0), 2),
                "rs_vs_btc_pct": round(float(r.get("price_change_24h_pct") or 0.0) - btc_chg, 2),
                "funding_rate": r.get("funding_rate"),
            }
            for r in liquid
        ],
        key=lambda x: x["rs_vs_btc_pct"],
        reverse=True,
    )

    if adv_pct >= 68.0 and btc_chg > 0.5:
        mstate = "MARKET_WIDE_BULLISH"
    elif adv_pct <= 32.0 and btc_chg < -2.0:
        mstate = "CORRELATED_SELLOFF"
    elif adv_pct <= 35.0 and btc_chg < -0.5:
        mstate = "MARKET_WIDE_BEARISH"
    elif abs(btc_chg - eth_chg) > 2.5:
        mstate = "ROTATION"
    elif 40.0 <= adv_pct <= 60.0:
        mstate = "MIXED"
    else:
        mstate = "HIGH_RISK_UNCERTAINTY"

    return {
        "status": "AVAILABLE",
        "market_state": mstate,
        "coverage_count": len(screen_rows),
        "advancers": adv,
        "decliners": dec,
        "flat": flat,
        "advancers_pct": adv_pct,
        "median_change_24h_pct": med_chg,
        "btc_change_24h_pct": round(btc_chg, 2),
        "eth_change_24h_pct": round(eth_chg, 2),
        "avg_funding_rate": round(float(np.mean(fundings)), 8) if fundings else None,
        "positive_funding_pct": round(sum(1 for x in fundings if x > 0) / len(fundings) * 100.0, 1) if fundings else None,
        "top_rs_vs_btc": rs_list[:5],
        "bottom_rs_vs_btc": rs_list[-5:],
        "screened_at_utc": screen_rows[0].get("screened_at_utc"),
    }

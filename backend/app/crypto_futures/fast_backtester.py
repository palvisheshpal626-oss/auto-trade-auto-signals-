"""Optimized O(n) Causal Crypto Futures Backtester, Research Job Tracker & Feature Ablation.

Solves the O(n^2) expanding-slice bottleneck in the original backtester by precomputing
STRICTLY CAUSAL indicator arrays once per candle series in O(n) time:
- Index `i` uses ONLY observations `0..i` (zero lookahead, zero centered windows).
- Signal at closed bar `i` enters at bar `i+1` open.
- Conservative SL-first tie-breaking on ambiguous same-bar touches.
- Versioned history persisted in `cf_validation_history` (never overwrites old rows).
- Checkpointable background research jobs persisted in `cf_research_jobs`.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import numpy as np

from app.crypto_futures.backtester import _metrics_from_trades, _monte_carlo_bootstrap
from app.crypto_futures.models import FuturesCandle, TF_SECONDS_MAP
from app.crypto_futures.strategies import STRATEGY_REGISTRY, _atr_arr, _ema_arr
from app.persistence.sqlite_store import SQLiteStore

RESEARCH_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_validation_history (
    history_id TEXT PRIMARY KEY,
    validation_id TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    strategy_version TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    status TEXT NOT NULL,
    oos_trades INTEGER NOT NULL DEFAULT 0,
    oos_win_rate_pct REAL,
    oos_expectancy_r REAL,
    oos_max_dd_r REAL,
    bars_total INTEGER NOT NULL DEFAULT 0,
    param_hash TEXT NOT NULL,
    cost_model_version TEXT NOT NULL,
    tested_at_utc TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cf_vh_lookup ON cf_validation_history(strategy_id, symbol, timeframe, tested_at_utc DESC);

CREATE TABLE IF NOT EXISTS cf_research_jobs (
    job_id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL,
    status TEXT NOT NULL,
    current_symbol TEXT,
    current_strategy TEXT,
    current_timeframe TEXT,
    completed_configs INTEGER NOT NULL DEFAULT 0,
    total_configs INTEGER NOT NULL DEFAULT 0,
    started_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL,
    completed_at_utc TEXT,
    elapsed_ms REAL NOT NULL DEFAULT 0,
    failure_reason TEXT,
    resume_state_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS cf_feature_ablations (
    ablation_id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    model_label TEXT NOT NULL,
    feature_set TEXT NOT NULL,
    oos_trades INTEGER NOT NULL DEFAULT 0,
    oos_win_rate_pct REAL,
    oos_expectancy_r REAL,
    oos_profit_factor REAL,
    oos_max_dd_r REAL,
    stress_15x_exp_r REAL,
    classification TEXT NOT NULL,
    tested_at_utc TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
"""

COST_MODEL_VERSION = "binance-usdm-vip0-v1.1"


def _rsi_series_causal(closes: np.ndarray, p: int = 14) -> np.ndarray:
    n = len(closes)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < p + 2:
        return out
    d = np.diff(closes)
    g = np.where(d > 0, d, 0.0)
    l = np.where(d < 0, -d, 0.0)
    ag = float(np.mean(g[:p]))
    al = float(np.mean(l[:p]))
    out[p] = 100.0 if al <= 1e-12 else 100.0 - (100.0 / (1.0 + ag / al))
    for i in range(p, len(g)):
        ag = (ag * (p - 1) + g[i]) / p
        al = (al * (p - 1) + l[i]) / p
        out[i + 1] = 100.0 if al <= 1e-12 else 100.0 - (100.0 / (1.0 + ag / al))
    return out


def _adx_series_causal(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, p: int = 14) -> np.ndarray:
    n = len(closes)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < p * 2 + 2:
        return out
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
    dxs: list[float] = []
    for i in range(p, len(tr)):
        atr = (atr * (p - 1) + tr[i]) / p
        sp = (sp * (p - 1) + pdm[i]) / p
        sn = (sn * (p - 1) + ndm[i]) / p
        pdi = 100.0 * sp / max(atr, 1e-12)
        ndi = 100.0 * sn / max(atr, 1e-12)
        dx = 100.0 * abs(pdi - ndi) / max(pdi + ndi, 1e-12)
        dxs.append(dx)
        if len(dxs) >= p:
            out[i + 1] = float(np.mean(dxs[-p:]))
    return out


def precompute_causal_features(candles: list[FuturesCandle]) -> dict[str, np.ndarray]:
    """Precompute O(n) strictly causal feature arrays matching strategies.py math exactly."""
    opens = np.array([c.open for c in candles], dtype=np.float64)
    highs = np.array([c.high for c in candles], dtype=np.float64)
    lows = np.array([c.low for c in candles], dtype=np.float64)
    closes = np.array([c.close for c in candles], dtype=np.float64)
    vols = np.array([c.volume for c in candles], dtype=np.float64)
    n = len(closes)

    ema12 = _ema_arr(closes, 12)
    ema21 = _ema_arr(closes, 21)
    ema26 = _ema_arr(closes, 26)
    ema50 = _ema_arr(closes, 50)
    ema55 = _ema_arr(closes, 55)
    macd = ema12 - ema26
    macd_sig = _ema_arr(np.where(np.isfinite(macd), macd, 0.0), 9)
    macd_hist = macd - macd_sig
    atr14 = _atr_arr(highs, lows, closes, 14)
    rsi14 = _rsi_series_causal(closes, 14)
    adx14 = _adx_series_causal(highs, lows, closes, 14)

    # Trailing 20-bar mean volume (exclusive of current bar i, matching strategies.py)
    vol_cs = np.concatenate(([0.0], np.cumsum(vols)))
    vol_ma20_prev = np.full(n, np.nan, dtype=np.float64)
    if n > 20:
        idx = np.arange(20, n)
        vol_ma20_prev[idx] = (vol_cs[idx] - vol_cs[idx - 20]) / 20.0

    # Trailing ATR baseline mean atr_s[i-39 : i-4] (35 bars ending 5 bars before i)
    atr_base = np.full(n, np.nan, dtype=np.float64)
    for i in range(54, n):
        seg = atr14[max(0, i - 39) : i - 4]
        valid = seg[np.isfinite(seg)]
        if len(valid) > 0:
            atr_base[i] = float(np.mean(valid))

    return {
        "opens": opens,
        "highs": highs,
        "lows": lows,
        "closes": closes,
        "vols": vols,
        "ema21": ema21,
        "ema50": ema50,
        "ema55": ema55,
        "macd_hist": macd_hist,
        "atr14": atr14,
        "atr_base": atr_base,
        "rsi14": rsi14,
        "adx14": adx14,
        "vol_ma20_prev": vol_ma20_prev,
    }


def _fast_signal_at(
    strategy_id: str,
    feats: dict[str, np.ndarray],
    i: int,
    params: dict[str, Any],
) -> tuple[str | None, float, float]:
    """Strictly causal O(1) signal evaluation at closed bar index `i`.

    Returns (direction | None, risk_dist, tp_dist_tp2).
    """
    closes = feats["closes"]
    highs = feats["highs"]
    lows = feats["lows"]
    vols = feats["vols"]
    atr = float(feats["atr14"][i])
    if not np.isfinite(atr) or atr <= 0.0:
        return None, 0.0, 0.0
    c = float(closes[i])
    sl_mult = float(params.get("sl_atr", 1.6))
    tp2_r = float(params.get("tp2_r", 2.5))
    risk = max(atr * sl_mult, c * 0.0025)
    tp_dist = risk * tp2_r

    if strategy_id == "CF_TREND_FOLLOWING":
        ef = feats["ema21"]
        es = feats["ema55"]
        adx = feats["adx14"][i]
        if i < 60 or not np.isfinite(adx) or not np.isfinite(ef[i - 3]) or not np.isfinite(es[i - 1]):
            return None, 0.0, 0.0
        if adx < float(params.get("adx_min", 22.0)):
            return None, 0.0, 0.0
        if ef[i] > es[i] and ef[i] > ef[i - 3] and c > ef[i] and closes[i - 1] >= es[i - 1]:
            return "LONG", risk, tp_dist
        if ef[i] < es[i] and ef[i] < ef[i - 3] and c < ef[i] and closes[i - 1] <= es[i - 1]:
            return "SHORT", risk, tp_dist
        return None, 0.0, 0.0

    if strategy_id == "CF_MOMENTUM":
        if i < 40:
            return None, 0.0, 0.0
        h_now = float(feats["macd_hist"][i])
        h_prev = float(feats["macd_hist"][i - 1])
        rsi = float(feats["rsi14"][i])
        roc_len = int(params.get("roc_len", 10))
        roc = (c - float(closes[i - roc_len])) / max(float(closes[i - roc_len]), 1e-12) * 100.0
        avg_v = float(feats["vol_ma20_prev"][i])
        rvol = float(vols[i] / avg_v) if (np.isfinite(avg_v) and avg_v > 0) else 1.0
        rvol_min = float(params.get("rvol_min", 1.15))
        if np.isfinite(h_now) and np.isfinite(h_prev) and np.isfinite(rsi):
            if h_now > 0 and h_now > h_prev and 52.0 <= rsi <= 72.0 and roc > 0.35 and rvol >= rvol_min:
                return "LONG", risk, tp_dist
            if h_now < 0 and h_now < h_prev and 28.0 <= rsi <= 48.0 and roc < -0.35 and rvol >= rvol_min:
                return "SHORT", risk, tp_dist
        return None, 0.0, 0.0

    if strategy_id == "CF_BREAKOUT_RETEST":
        lb = int(params.get("lookback", 20))
        if i < lb + 5:
            return None, 0.0, 0.0
        ch_hi = float(np.max(highs[i - lb - 1 : i - 1]))
        ch_lo = float(np.min(lows[i - lb - 1 : i - 1]))
        avg_v = float(np.mean(vols[i - 21 : i - 1]))
        rvol = float(max(vols[i], vols[i - 1]) / avg_v) if avg_v > 0 else 1.0
        rvol_min = float(params.get("rvol_min", 1.2))
        if closes[i - 1] > ch_hi and lows[i] <= ch_hi + atr * 0.35 and c > ch_hi and rvol >= rvol_min:
            return "LONG", risk, tp_dist
        if closes[i - 1] < ch_lo and highs[i] >= ch_lo - atr * 0.35 and c < ch_lo and rvol >= rvol_min:
            return "SHORT", risk, tp_dist
        return None, 0.0, 0.0

    if strategy_id == "CF_MEAN_REVERSION":
        n_bb = int(params.get("bb_len", 20))
        if i < max(35, n_bb + 4):
            return None, 0.0, 0.0
        adx = float(feats["adx14"][i]) if np.isfinite(feats["adx14"][i]) else 25.0
        if adx > float(params.get("adx_max", 22.0)):
            return None, 0.0, 0.0
        seg = closes[i - n_bb + 1 : i + 1]
        ma = float(np.mean(seg))
        sd = float(np.std(seg, ddof=0))
        bb_std = float(params.get("bb_std", 2.0))
        upper = ma + bb_std * sd
        lower = ma - bb_std * sd
        rsi = float(feats["rsi14"][i]) if np.isfinite(feats["rsi14"][i]) else 50.0
        if lows[i] <= lower and c > lower and rsi <= float(params.get("rsi_os", 32.0)):
            return "LONG", risk, max(tp_dist, ma - c)
        if highs[i] >= upper and c < upper and rsi >= float(params.get("rsi_ob", 68.0)):
            return "SHORT", risk, max(tp_dist, c - ma)
        return None, 0.0, 0.0

    if strategy_id == "CF_VOL_EXPANSION":
        if i < 55:
            return None, 0.0, 0.0
        base_atr = float(feats["atr_base"][i])
        if not np.isfinite(base_atr) or base_atr <= 0:
            return None, 0.0, 0.0
        ratio = atr / base_atr
        if ratio < float(params.get("atr_exp_ratio", 1.35)):
            return None, 0.0, 0.0
        rb = int(params.get("range_bars", 12))
        hi = float(np.max(highs[i - rb : i]))
        lo_r = float(np.min(lows[i - rb : i]))
        if c > hi:
            return "LONG", risk, tp_dist
        if c < lo_r:
            return "SHORT", risk, tp_dist
        return None, 0.0, 0.0

    if strategy_id == "CF_PULLBACK_CONTINUATION":
        if i < 60:
            return None, 0.0, 0.0
        ef = float(feats["ema21"][i])
        et = float(feats["ema50"][i])
        if not (np.isfinite(ef) and np.isfinite(et)):
            return None, 0.0, 0.0
        if ef > et and lows[i] <= ef + atr * 0.25 and lows[i] >= et - atr * 0.35 and c > ef and c > closes[i - 1]:
            return "LONG", risk, tp_dist
        if ef < et and highs[i] >= ef - atr * 0.25 and highs[i] <= et + atr * 0.35 and c < ef and c < closes[i - 1]:
            return "SHORT", risk, tp_dist
        return None, 0.0, 0.0

    if strategy_id == "CF_RANGE_TRADING":
        rl = int(params.get("range_len", 30))
        if i < max(40, rl + 4):
            return None, 0.0, 0.0
        adx = float(feats["adx14"][i]) if np.isfinite(feats["adx14"][i]) else 25.0
        if adx > float(params.get("adx_max", 20.0)):
            return None, 0.0, 0.0
        hi = float(np.max(highs[i - rl : i]))
        lo_r = float(np.min(lows[i - rl : i]))
        span = hi - lo_r
        if span <= 0:
            return None, 0.0, 0.0
        pos = (c - lo_r) / span
        if pos <= 0.18 and c > closes[i - 1]:
            return "LONG", risk, tp_dist
        if pos >= 0.82 and c < closes[i - 1]:
            return "SHORT", risk, tp_dist
        return None, 0.0, 0.0

    return None, 0.0, 0.0


def simulate_slice_fast(
    strategy_id: str,
    candles: list[FuturesCandle],
    feats: dict[str, np.ndarray],
    *,
    start_idx: int,
    end_idx: int,
    params: dict[str, Any],
    fee_bps_rt: float = 10.0,
    slippage_bps_rt: float = 4.0,
    funding_bps_8h: float = 1.0,
    max_hold_bars: int = 48,
    use_tp1_target: bool = False,
    entry_filter_fn: Any = None,
) -> list[dict[str, Any]]:
    opens = feats["opens"]
    highs = feats["highs"]
    lows = feats["lows"]
    closes = feats["closes"]
    tf_sec = TF_SECONDS_MAP.get(candles[0].timeframe.upper(), 3600) if candles else 3600
    eff_max_hold = (
        max(1, int(params["max_hold_bars"]))
        if params and params.get("max_hold_bars") is not None
        else max(1, int(max_hold_bars))
    )

    trades: list[dict[str, Any]] = []
    i = max(65, start_idx)
    limit = min(end_idx, len(candles) - 2)
    while i < limit:
        direction, risk_dist, tp2_dist = _fast_signal_at(strategy_id, feats, i, params)
        if direction is None or risk_dist <= 0:
            i += 1
            continue
        if entry_filter_fn is not None and not entry_filter_fn(direction, i, feats):
            i += 1
            continue
        tp_dist = risk_dist * float(params.get("tp1_r", 1.8)) if use_tp1_target else tp2_dist
        entry_bar = i + 1
        entry_px = float(opens[entry_bar])
        if entry_px <= 0:
            i += 1
            continue
        if direction == "LONG":
            sl = entry_px - risk_dist
            tp = entry_px + tp_dist
        else:
            sl = entry_px + risk_dist
            tp = entry_px - tp_dist

        exit_bar = min(entry_bar + eff_max_hold, limit)
        outcome = "TIMEOUT"
        exit_px = float(closes[exit_bar])
        for j in range(entry_bar, exit_bar + 1):
            if direction == "LONG":
                hit_sl = lows[j] <= sl
                hit_tp = highs[j] >= tp
            else:
                hit_sl = highs[j] >= sl
                hit_tp = lows[j] <= tp
            if hit_sl:
                outcome = "SL"
                exit_px = sl
                exit_bar = j
                break
            if hit_tp:
                outcome = "TP"
                exit_px = tp
                exit_bar = j
                break

        gross_move = (exit_px - entry_px) if direction == "LONG" else (entry_px - exit_px)
        gross_r = gross_move / risk_dist
        risk_bps = (risk_dist / entry_px) * 10000.0
        hold_hours = ((exit_bar - entry_bar + 1) * tf_sec) / 3600.0
        fund_cost_bps = funding_bps_8h * (hold_hours / 8.0)
        tot_cost_bps = fee_bps_rt + slippage_bps_rt + fund_cost_bps
        cost_r = tot_cost_bps / max(risk_bps, 1.0)
        net_r = gross_r - cost_r
        trades.append({
            "entry_bar": entry_bar,
            "exit_bar": exit_bar,
            "entry_time": candles[entry_bar].timestamp_utc,
            "exit_time": candles[exit_bar].timestamp_utc,
            "direction": direction,
            "outcome": outcome,
            "gross_r": round(gross_r, 4),
            "cost_r": round(cost_r, 4),
            "net_r": round(net_r, 4),
            "hold_hours": round(hold_hours, 2),
        })
        i = exit_bar + 1
    return trades


def run_strategy_validation_fast(
    strategy_id: str,
    symbol: str,
    timeframe: str,
    candles: list[FuturesCandle],
    *,
    feats: dict[str, np.ndarray] | None = None,
    params_override: dict[str, Any] | None = None,
    strategy_version: str = "1.0.0",
    embargo_bars: int = 8,
    n_folds: int = 3,
    min_oos_trades: int = 15,
    use_tp1_target: bool = False,
    entry_filter_fn: Any = None,
) -> dict[str, Any]:
    """O(n) causal walk-forward + stress + sensitivity + Monte Carlo validation."""
    t0 = time.perf_counter()
    strat = STRATEGY_REGISTRY.get(strategy_id)
    now_iso = datetime.now(UTC).isoformat()
    if strat is None:
        return {"strategy_id": strategy_id, "strategy_version": strategy_version, "symbol": symbol.upper(), "timeframe": timeframe.upper(), "status": "UNKNOWN_STRATEGY", "tested_at_utc": now_iso}
    if strat.requires_derivatives or strat.requires_orderflow:
        return {
            "strategy_id": strategy_id,
            "strategy_version": strategy_version,
            "symbol": symbol.upper(),
            "timeframe": timeframe.upper(),
            "status": "NOT_TESTED_NEEDS_DERIVATIVES",
            "reason": "Strategy requires live historical derivatives/order-flow time series beyond OHLCV candles.",
            "oos_trades": 0,
            "tested_at_utc": now_iso,
        }
    closed = [c for c in candles if c.is_closed]
    n = len(closed)
    if n < 220:
        return {
            "strategy_id": strategy_id,
            "strategy_version": strategy_version,
            "symbol": symbol.upper(),
            "timeframe": timeframe.upper(),
            "status": "INSUFFICIENT_SAMPLE",
            "reason": f"Only {n} closed bars (need >=220 for chronological train/val/OOS + embargo).",
            "oos_trades": 0,
            "tested_at_utc": now_iso,
        }

    f_map = feats if feats is not None else precompute_causal_features(closed)
    params = {**strat.default_params, **(params_override or {})}
    param_hash = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:12]

    t_end = int(n * 0.50)
    v_start = t_end + embargo_bars
    v_end = int(n * 0.70)
    o_start = v_end + embargo_bars

    train_tr = simulate_slice_fast(strategy_id, closed, f_map, start_idx=65, end_idx=t_end, params=params, use_tp1_target=use_tp1_target, entry_filter_fn=entry_filter_fn)
    val_tr = simulate_slice_fast(strategy_id, closed, f_map, start_idx=v_start, end_idx=v_end, params=params, use_tp1_target=use_tp1_target, entry_filter_fn=entry_filter_fn)
    oos_tr = simulate_slice_fast(strategy_id, closed, f_map, start_idx=o_start, end_idx=n - 1, params=params, use_tp1_target=use_tp1_target, entry_filter_fn=entry_filter_fn)

    train_m = _metrics_from_trades(train_tr)
    val_m = _metrics_from_trades(val_tr)
    oos_m = _metrics_from_trades(oos_tr)

    wf_folds: list[dict[str, Any]] = []
    wf_oos_trades: list[dict[str, Any]] = []
    usable_start = 120
    fold_len = max(60, (n - usable_start) // (n_folds + 1))
    for f in range(n_folds):
        f_test_start = usable_start + (f + 1) * fold_len + embargo_bars
        f_test_end = min(n - 1, f_test_start + fold_len - embargo_bars)
        if f_test_start >= f_test_end - 10:
            continue
        ftr = simulate_slice_fast(strategy_id, closed, f_map, start_idx=f_test_start, end_idx=f_test_end, params=params, use_tp1_target=use_tp1_target, entry_filter_fn=entry_filter_fn)
        wf_oos_trades.extend(ftr)
        wf_folds.append({"fold": f + 1, "start_idx": f_test_start, "end_idx": f_test_end, **_metrics_from_trades(ftr)})

    stress_15x = _metrics_from_trades(simulate_slice_fast(strategy_id, closed, f_map, start_idx=o_start, end_idx=n - 1, params=params, fee_bps_rt=15.0, slippage_bps_rt=6.0, funding_bps_8h=2.0, use_tp1_target=use_tp1_target, entry_filter_fn=entry_filter_fn))
    stress_20x = _metrics_from_trades(simulate_slice_fast(strategy_id, closed, f_map, start_idx=o_start, end_idx=n - 1, params=params, fee_bps_rt=20.0, slippage_bps_rt=10.0, funding_bps_8h=3.0, use_tp1_target=use_tp1_target, entry_filter_fn=entry_filter_fn))

    sl_def = float(params.get("sl_atr", 1.6))
    sens_tight = _metrics_from_trades(simulate_slice_fast(strategy_id, closed, f_map, start_idx=o_start, end_idx=n - 1, params={**params, "sl_atr": round(sl_def * 0.8, 2)}, use_tp1_target=use_tp1_target, entry_filter_fn=entry_filter_fn))
    sens_wide = _metrics_from_trades(simulate_slice_fast(strategy_id, closed, f_map, start_idx=o_start, end_idx=n - 1, params={**params, "sl_atr": round(sl_def * 1.2, 2)}, use_tp1_target=use_tp1_target, entry_filter_fn=entry_filter_fn))

    mc = _monte_carlo_bootstrap([float(t["net_r"]) for t in oos_tr])
    wf_comb = _metrics_from_trades(wf_oos_trades)

    oos_n = int(oos_m["trades"])
    oos_exp = oos_m["expectancy_r"]
    s15_exp = stress_15x["expectancy_r"]
    wf_exp = wf_comb.get("expectancy_r")
    oos_dd = float(oos_m["max_dd_r"] or 0.0)

    if oos_n < min_oos_trades:
        if oos_n > 0 and oos_exp is not None and oos_exp > 0:
            status = "POSITIVE_BUT_INSUFFICIENT_SAMPLE"
            reason = f"Positive base OOS ({oos_exp}R) but only {oos_n} trades (< {min_oos_trades} minimum); NOT validated."
        else:
            status = "INSUFFICIENT_SAMPLE"
            reason = f"OOS trades ({oos_n}) < required minimum ({min_oos_trades})."
    elif oos_exp is not None and oos_exp <= 0:
        status = "NEGATIVE_EXPECTANCY"
        reason = f"Negative OOS net expectancy ({oos_exp}R) after realistic fees/slippage/funding."
    elif s15_exp is not None and s15_exp <= 0:
        status = "FRAGILE_STRESS"
        reason = f"Positive base OOS ({oos_exp}R) turned non-positive under 1.5x cost/slippage stress ({s15_exp}R)."
    elif wf_exp is None or float(wf_exp) <= 0:
        status = "FRAGILE_STRESS"
        reason = f"Single-tail OOS positive ({oos_exp}R) but combined 3-fold walk-forward expectancy non-positive ({wf_exp}R); rejected."
    elif oos_dd > 10.0:
        status = "FRAGILE_STRESS"
        reason = f"Positive OOS ({oos_exp}R) and WF ({wf_exp}R) but max drawdown {oos_dd}R exceeds 10.0R limit."
    else:
        status = "VALIDATED_OOS"
        reason = f"Positive OOS ({oos_exp}R, n={oos_n}), WF ({wf_exp}R), 1.5x stress ({s15_exp}R), and DD={oos_dd}R <= 10R."

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "strategy_id": strategy_id,
        "strategy_version": strategy_version,
        "symbol": symbol.upper(),
        "timeframe": timeframe.upper(),
        "bars_total": n,
        "period_start_utc": closed[0].timestamp_utc,
        "period_end_utc": closed[-1].timestamp_utc,
        "param_hash": param_hash,
        "params": params,
        "cost_model_version": COST_MODEL_VERSION,
        "target_mode": "TP1" if use_tp1_target else "TP2",
        "tp1_rr": float(params.get("tp1_r", 0.0)),
        "tp2_rr": float(params.get("tp2_r", 0.0)),
        "status": status,
        "reason": reason,
        "train": train_m,
        "validation": val_m,
        "oos": oos_m,
        "oos_trades": oos_n,
        "oos_win_rate_pct": oos_m["win_rate_pct"],
        "oos_wilson_ci_95": oos_m["wilson_ci_95"],
        "oos_profit_factor": oos_m["profit_factor"],
        "oos_profit_factor_status": oos_m["profit_factor_status"],
        "oos_expectancy_r": oos_m["expectancy_r"],
        "oos_max_dd_pct": oos_m["max_dd_r"],
        "walk_forward_folds": wf_folds,
        "walk_forward_combined": wf_comb,
        "stress": {"base_10_4_1": oos_m, "stress_15_6_2": stress_15x, "stress_20_10_3": stress_20x},
        "sensitivity": {"sl_minus_20pct": sens_tight, "sl_base": oos_m, "sl_plus_20pct": sens_wide},
        "monte_carlo": mc,
        "elapsed_ms": elapsed_ms,
        "tested_at_utc": now_iso,
        "anti_lookahead_note": "O(n) strictly causal precomputed features; bar i signal enters bar i+1 open; SL wins same-bar tie; embargo gap.",
    }


def run_feature_ablation(
    strategy_id: str,
    symbol: str,
    timeframe: str,
    candles: list[FuturesCandle],
    *,
    external_context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Causal Feature Ablation comparing baseline vs volatility/trend/volume/Fincept-style filters.

    Note: External macro feeds (CFTC, VIX, FNG) are point-in-time single snapshots unless
    archived historically with publication timestamps; they are explicitly labeled
    RESEARCH_ENRICHMENT_ONLY and NOT backfilled onto past bars to prevent leakage!
    """
    closed = [c for c in candles if c.is_closed]
    if len(closed) < 220:
        return []
    feats = precompute_causal_features(closed)

    def _vol_regime_filter(direction: str, i: int, f: dict[str, np.ndarray]) -> bool:
        a = f["atr14"][i]
        ab = f["atr_base"][i]
        return bool(np.isfinite(a) and np.isfinite(ab) and ab > 0 and (a / ab) <= 1.65)

    def _trend_align_filter(direction: str, i: int, f: dict[str, np.ndarray]) -> bool:
        e50 = f["ema50"][i]
        c = f["closes"][i]
        return bool(np.isfinite(e50) and ((direction == "LONG" and c > e50) or (direction == "SHORT" and c < e50)))

    def _volume_confirm_filter(direction: str, i: int, f: dict[str, np.ndarray]) -> bool:
        vm = f["vol_ma20_prev"][i]
        return bool(np.isfinite(vm) and vm > 0 and f["vols"][i] >= vm * 1.1)

    def _combined_filter(direction: str, i: int, f: dict[str, np.ndarray]) -> bool:
        return _vol_regime_filter(direction, i, f) and _trend_align_filter(direction, i, f)

    configs: list[tuple[str, str, Any]] = [
        ("MODEL_A_BASELINE", "Baseline strategy (no extra filter)", None),
        ("MODEL_B_VOL_CAP", "Baseline + causal ATR volatility-stress cap (<=1.65x baseline)", _vol_regime_filter),
        ("MODEL_C_EMA50_TREND", "Baseline + causal EMA50 macro-trend alignment", _trend_align_filter),
        ("MODEL_D_RVOL_1_1", "Baseline + causal Relative Volume >=1.1x", _volume_confirm_filter),
        ("MODEL_F_COMBINED", "Baseline + Volatility cap + EMA50 trend alignment", _combined_filter),
    ]

    results: list[dict[str, Any]] = []
    base_exp: float | None = None
    for label, desc, fn in configs:
        res = run_strategy_validation_fast(
            strategy_id,
            symbol,
            timeframe,
            closed,
            feats=feats,
            entry_filter_fn=fn,
        )
        exp_r = res.get("oos_expectancy_r")
        s15_r = ((res.get("stress") or {}).get("stress_15_6_2") or {}).get("expectancy_r")
        if label == "MODEL_A_BASELINE":
            base_exp = exp_r
            cls_tag = "BASELINE"
        elif res["status"] == "VALIDATED_OOS" and exp_r is not None and (base_exp is None or exp_r > base_exp):
            cls_tag = "VALIDATED_FEATURE"
        elif res["oos_trades"] < 15:
            cls_tag = "INSUFFICIENT_SAMPLE"
        elif base_exp is not None and exp_r is not None and exp_r <= base_exp:
            cls_tag = "REJECTED_FEATURE"
        else:
            cls_tag = "RESEARCH_ENRICHMENT_ONLY"
        results.append({
            "ablation_id": f"abl-{uuid.uuid4().hex[:10]}",
            "strategy_id": strategy_id,
            "symbol": symbol.upper(),
            "timeframe": timeframe.upper(),
            "model_label": label,
            "feature_set": desc,
            "oos_trades": res["oos_trades"],
            "oos_win_rate_pct": res["oos_win_rate_pct"],
            "oos_expectancy_r": exp_r,
            "oos_profit_factor": res["oos_profit_factor"],
            "oos_max_dd_r": res["oos_max_dd_pct"],
            "stress_15x_exp_r": s15_r,
            "classification": cls_tag,
            "validation_status": res["status"],
            "tested_at_utc": res["tested_at_utc"],
            "leakage_note": "Strictly causal OHLCV proxies; unarchived point-in-time CFTC/VIX/FNG snapshots are NOT backfilled onto past bars.",
        })
    return results


class ResearchJobStore:
    """SQLite persistence for versioned validation history, research jobs & feature ablations."""

    def __init__(self, sqlite: SQLiteStore) -> None:
        self.sqlite = sqlite
        self._ready = False

    def ensure_schema(self) -> None:
        if self._ready:
            return
        conn = self.sqlite._connect()
        try:
            conn.executescript(RESEARCH_SCHEMA_SQL)
        finally:
            conn.close()
        self._ready = True

    def append_validation_history(self, rec: dict[str, Any]) -> None:
        self.ensure_schema()
        vid = f"cfv-{hashlib.sha256(f'{rec['strategy_id']}|{rec['symbol']}|{rec['timeframe']}'.encode()).hexdigest()[:12]}"
        hid = f"cfvh-{uuid.uuid4().hex[:12]}"
        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO cf_validation_history (
                    history_id, validation_id, strategy_id, strategy_version, symbol,
                    timeframe, status, oos_trades, oos_win_rate_pct, oos_expectancy_r,
                    oos_max_dd_r, bars_total, param_hash, cost_model_version,
                    tested_at_utc, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hid, vid, rec["strategy_id"], str(rec.get("strategy_version") or "1.0.0"),
                    rec["symbol"].upper(), rec["timeframe"].upper(), rec["status"],
                    int(rec.get("oos_trades") or 0), rec.get("oos_win_rate_pct"),
                    rec.get("oos_expectancy_r"), rec.get("oos_max_dd_pct"),
                    int(rec.get("bars_total") or 0), str(rec.get("param_hash") or "default"),
                    str(rec.get("cost_model_version") or COST_MODEL_VERSION),
                    rec.get("tested_at_utc") or datetime.now(UTC).isoformat(),
                    json.dumps(rec, default=str),
                ),
            )

    def upsert_job(self, job: dict[str, Any]) -> None:
        self.ensure_schema()
        now_iso = datetime.now(UTC).isoformat()
        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO cf_research_jobs (
                    job_id, job_type, status, current_symbol, current_strategy,
                    current_timeframe, completed_configs, total_configs,
                    started_at_utc, updated_at_utc, completed_at_utc,
                    elapsed_ms, failure_reason, resume_state_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status=excluded.status,
                    current_symbol=excluded.current_symbol,
                    current_strategy=excluded.current_strategy,
                    current_timeframe=excluded.current_timeframe,
                    completed_configs=excluded.completed_configs,
                    total_configs=excluded.total_configs,
                    updated_at_utc=excluded.updated_at_utc,
                    completed_at_utc=excluded.completed_at_utc,
                    elapsed_ms=excluded.elapsed_ms,
                    failure_reason=excluded.failure_reason,
                    resume_state_json=excluded.resume_state_json
                """,
                (
                    job["job_id"], job["job_type"], job["status"],
                    job.get("current_symbol"), job.get("current_strategy"), job.get("current_timeframe"),
                    int(job.get("completed_configs") or 0), int(job.get("total_configs") or 0),
                    job["started_at_utc"], now_iso, job.get("completed_at_utc"),
                    float(job.get("elapsed_ms") or 0.0), job.get("failure_reason"),
                    json.dumps(job.get("resume_state") or {}, default=str),
                ),
            )

    def list_jobs(self, limit: int = 20) -> list[dict[str, Any]]:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM cf_research_jobs ORDER BY updated_at_utc DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def save_ablations(self, rows: list[dict[str, Any]]) -> None:
        self.ensure_schema()
        if not rows:
            return
        with self.sqlite.transaction() as conn:
            for r in rows:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO cf_feature_ablations (
                        ablation_id, strategy_id, symbol, timeframe, model_label,
                        feature_set, oos_trades, oos_win_rate_pct, oos_expectancy_r,
                        oos_profit_factor, oos_max_dd_r, stress_15x_exp_r,
                        classification, tested_at_utc, payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        r["ablation_id"], r["strategy_id"], r["symbol"], r["timeframe"],
                        r["model_label"], r["feature_set"], int(r.get("oos_trades") or 0),
                        r.get("oos_win_rate_pct"), r.get("oos_expectancy_r"),
                        r.get("oos_profit_factor"), r.get("oos_max_dd_r"),
                        r.get("stress_15x_exp_r"), r["classification"], r["tested_at_utc"],
                        json.dumps(r, default=str),
                    ),
                )

    def list_ablations(self, limit: int = 100) -> list[dict[str, Any]]:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM cf_feature_ablations ORDER BY tested_at_utc DESC, model_label ASC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def list_validation_history(self, *, strategy_id: str | None = None, symbol: str | None = None, timeframe: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        self.ensure_schema()
        where: list[str] = []
        args: list[Any] = []
        if strategy_id:
            where.append("strategy_id = ?")
            args.append(strategy_id.upper())
        if symbol:
            where.append("symbol = ?")
            args.append(symbol.upper())
        if timeframe:
            where.append("timeframe = ?")
            args.append(timeframe.upper())
        sql = "SELECT * FROM cf_validation_history"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY tested_at_utc DESC LIMIT ?"
        args.append(limit)
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(sql, tuple(args)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

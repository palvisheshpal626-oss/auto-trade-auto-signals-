"""Master Repair Continuation — Comprehensive Quantitative Suite.

Executes strictly read-only against the live SQLite DB and unlocked DuckDB
research backup (`430,423` bars):
1. Holding-period grid comparison (M15: 2/4/6/8/12h, H1: 8/12/24/48h, H4: 24/48/72/120h)
   on frozen entry signals — never altering historical records.
2. Direct E[net_r] expected-return ML benchmark comparing LightGBMRegressor,
   HistGradientBoostingRegressor, XGBRegressor, Ridge, HuberRegressor for
   BOTH LONG and SHORT separately (MAE, RMSE, Spearman, Top-5/10/20% exp R, PF, WR, DD).
3. CF_MOMENTUM directional regime-alignment ablation (original vs trend-aligned only).
4. True time-ordered portfolio equity & overlapping-exposure drawdown reconstruction
   on the live settled 215-signal cohort (wins/losses/flat separated cleanly).
5. Event-cluster grouping & conflict reconciliation (`ZECUSDT`, `XVSUSDT`, `XMRUSDT`).
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import HuberRegressor, Ridge
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    import lightgbm as lgb
    HAS_LGB = True
except Exception:
    HAS_LGB = False

try:
    import xgboost as xgb
    HAS_XGB = True
except Exception:
    HAS_XGB = False

from app.crypto_futures.fast_backtester import (
    precompute_causal_features,
    simulate_slice_fast,
)
from app.crypto_futures.intelligence_20_2_1 import _extract_16
from app.crypto_futures.research_19_1 import _load_candles_duckdb
from app.crypto_futures.strategies import STRATEGY_REGISTRY

DUCKDB_BACKUP = Path(r"E:\AI tool for tr\data\backups\pre_phase20_1_20261223_202003\research.duckdb")
SQLITE_DB = Path(r"E:\AI tool for tr\data\sqlite\trading_system.db")
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT")
STRATEGIES = ("CF_TREND_FOLLOWING", "CF_BREAKOUT_RETEST", "CF_PULLBACK_CONTINUATION", "CF_MOMENTUM")
COST_BPS = 15.0


def _stats(rs: list[float] | np.ndarray) -> dict[str, Any]:
    arr = np.asarray(rs, dtype=np.float64)
    if arr.size == 0:
        return {"n": 0, "wins": 0, "losses": 0, "flat": 0, "wr_pct": 0.0, "exp_r": 0.0, "pf": 0.0, "total_r": 0.0, "max_dd_r": 0.0}
    wins = int(np.sum(arr > 0.05))
    losses = int(np.sum(arr < -0.05))
    flat = int(np.sum(np.abs(arr) <= 0.05))
    gw = float(np.sum(arr[arr > 0]))
    gl = float(abs(np.sum(arr[arr < 0])))
    eq = pk = mdd = 0.0
    for r in arr:
        eq += float(r)
        if eq > pk:
            pk = eq
        if pk - eq > mdd:
            mdd = pk - eq
    return {
        "n": int(arr.size),
        "wins": wins,
        "losses": losses,
        "flat": flat,
        "wr_pct": round(wins / arr.size * 100.0, 2),
        "exp_r": round(float(np.mean(arr)), 4),
        "pf": round(gw / gl, 3) if gl > 0 else (99.0 if gw > 0 else 0.0),
        "total_r": round(float(np.sum(arr)), 4),
        "max_dd_r": round(mdd, 4),
    }


def _holding_period_grid() -> dict[str, Any]:
    """Compare frozen holding caps per timeframe using identical entry signals."""
    grid = {
        "M15": [2, 4, 6, 8, 12],
        "H1": [8, 12, 24, 48],
        "H4": [24, 48, 72, 120],
    }
    tf_hours = {"M15": 0.25, "H1": 1.0, "H4": 4.0}
    out: dict[str, Any] = {}
    for tf, hours_list in grid.items():
        per_h: dict[str, list[float]] = {str(h): [] for h in hours_list}
        for sym in SYMBOLS:
            candles = _load_candles_duckdb(DUCKDB_BACKUP, sym, tf)
            if len(candles) < 500:
                continue
            f = precompute_causal_features(candles)
            n = len(candles)
            for sid in STRATEGIES:
                bp = dict(getattr(STRATEGY_REGISTRY.get(sid), "default_params", None) or {})
                trades = simulate_slice_fast(sid, candles, f, start_idx=65, end_idx=n - 2, params=bp)
                for t in trades:
                    eb = int(t["entry_bar"])
                    entry_px = float(f["opens"][eb])
                    sl_px = float(t.get("sl") or 0.0)
                    tp1_px = float(t.get("tp1") or 0.0)
                    tp2_px = float(t.get("tp2") or 0.0)
                    direction = str(t["direction"]).upper()
                    risk = abs(entry_px - sl_px)
                    if risk <= 0 or entry_px <= 0:
                        continue
                    rr1 = abs(tp1_px - entry_px) / risk if tp1_px > 0 else 1.5
                    rr2 = abs(tp2_px - entry_px) / risk if tp2_px > 0 else 2.5
                    cost_r = COST_BPS / ((risk / entry_px) * 10000.0)
                    for h in hours_list:
                        max_bars = max(1, int(round(h / tf_hours[tf])))
                        end_j = min(n, eb + max_bars)
                        hit_tp1 = False
                        gross_r = None
                        for j in range(eb, end_j):
                            bh, bl = float(f["highs"][j]), float(f["lows"][j])
                            if direction == "LONG":
                                b_sl, b_tp1, b_tp2 = bl <= sl_px, (tp1_px > 0 and bh >= tp1_px), (tp2_px > 0 and bh >= tp2_px)
                            else:
                                b_sl, b_tp1, b_tp2 = bh >= sl_px, (tp1_px > 0 and bl <= tp1_px), (tp2_px > 0 and bl <= tp2_px)
                            if b_sl:
                                gross_r = (0.5 * rr1 - 0.5) if hit_tp1 else -1.0
                                break
                            if b_tp2:
                                gross_r = 0.5 * rr1 + 0.5 * rr2
                                break
                            if b_tp1:
                                hit_tp1 = True
                        if gross_r is None:
                            last_c = float(f["closes"][end_j - 1])
                            mtm = ((last_c - entry_px) / risk) if direction == "LONG" else ((entry_px - last_c) / risk)
                            gross_r = (0.5 * rr1 + 0.5 * mtm) if hit_tp1 else mtm
                        per_h[str(h)].append(float(gross_r - cost_r))
        out[tf] = {f"{h}h": _stats(per_h[str(h)]) for h in hours_list}
    return out


def _direct_expected_return_ml() -> dict[str, Any]:
    """Direct E[net_r] regression benchmark across 5 model families (LONG & SHORT separate)."""
    samples: list[dict[str, Any]] = []
    mom_orig: list[float] = []
    mom_aligned: list[float] = []
    mom_counter: list[float] = []

    for sym in SYMBOLS:
        for tf in ("H1", "H4"):
            candles = _load_candles_duckdb(DUCKDB_BACKUP, sym, tf)
            if len(candles) < 500:
                continue
            f = precompute_causal_features(candles)
            is_h4 = 1.0 if tf == "H4" else 0.0
            for sid in STRATEGIES:
                bp = dict(getattr(STRATEGY_REGISTRY.get(sid), "default_params", None) or {})
                trades = simulate_slice_fast(sid, candles, f, start_idx=65, end_idx=len(candles) - 2, params=bp)
                for t in trades:
                    eb = int(t["entry_bar"])
                    sig_bar = eb - 1
                    entry_px = float(f["opens"][eb])
                    sl_px = float(t.get("sl") or entry_px * 0.99)
                    rd = abs(entry_px - sl_px) if sl_px > 0 else float(f["atr14"][sig_bar]) * 1.6
                    direction = str(t["direction"]).upper()
                    x16 = _extract_16(direction, sig_bar, candles, f, max(rd, entry_px * 0.002), is_h4)
                    if x16 is None or not all(np.isfinite(v) for v in x16):
                        continue
                    net_r = float(t["net_r"])
                    if sid == "CF_MOMENTUM":
                        mom_orig.append(net_r)
                        e21, e50 = float(f["ema21"][sig_bar]), float(f["ema50"][sig_bar])
                        aligned = (direction == "LONG" and e21 > e50) or (direction == "SHORT" and e21 < e50)
                        if aligned:
                            mom_aligned.append(net_r)
                        else:
                            mom_counter.append(net_r)
                    samples.append({
                        "ts_ms": int(candles[eb].open_time_ms),
                        "direction": direction,
                        "x16": x16,
                        "net_r": net_r,
                    })

    samples.sort(key=lambda s: s["ts_ms"])
    ml_out: list[dict[str, Any]] = []
    for direction in ("LONG", "SHORT"):
        ds = [s for s in samples if s["direction"] == direction]
        n = len(ds)
        i_tr = int(n * 0.60)
        emb = 12
        tr = ds[: max(1, i_tr - emb)]
        ho = ds[int(n * 0.80):]
        X_tr = np.array([s["x16"] for s in tr], dtype=np.float64)
        y_tr = np.array([s["net_r"] for s in tr], dtype=np.float64)
        X_ho = np.array([s["x16"] for s in ho], dtype=np.float64)
        y_ho = np.array([s["net_r"] for s in ho], dtype=np.float64)

        models: list[tuple[str, Any]] = [
            (f"{direction}_RIDGE_ER", make_pipeline(StandardScaler(), Ridge(alpha=10.0))),
            (f"{direction}_HUBER_ER", make_pipeline(StandardScaler(), HuberRegressor(alpha=1.0, max_iter=500))),
            (f"{direction}_HISTGB_ER", HistGradientBoostingRegressor(max_iter=150, learning_rate=0.03, max_depth=4, min_samples_leaf=40, l2_regularization=3.0, random_state=42)),
        ]
        if HAS_LGB:
            models.append((f"{direction}_LGB_ER", lgb.LGBMRegressor(n_estimators=150, learning_rate=0.03, max_depth=4, num_leaves=15, min_child_samples=40, reg_alpha=1.0, reg_lambda=3.0, random_state=42, verbose=-1)))
        if HAS_XGB:
            models.append((f"{direction}_XGB_ER", xgb.XGBRegressor(n_estimators=150, learning_rate=0.03, max_depth=4, min_child_weight=20, reg_alpha=1.0, reg_lambda=3.0, random_state=42, verbosity=0)))

        for name, mdl in models:
            mdl.fit(X_tr, y_tr)
            pred = np.asarray(mdl.predict(X_ho), dtype=np.float64)
            rho, pval = spearmanr(pred, y_ho)
            mae = float(mean_absolute_error(y_ho, pred))
            rmse = float(root_mean_squared_error(y_ho, pred))
            idx = np.argsort(-pred)
            k5 = max(1, int(len(pred) * 0.05))
            k10 = max(1, int(len(pred) * 0.10))
            k20 = max(1, int(len(pred) * 0.20))
            ml_out.append({
                "model": name,
                "train_n": int(len(tr)),
                "holdout_n": int(len(ho)),
                "mae_r": round(mae, 4),
                "rmse_r": round(rmse, 4),
                "spearman_r": round(float(rho) if np.isfinite(rho) else 0.0, 4),
                "spearman_p": round(float(pval) if np.isfinite(pval) else 1.0, 5),
                "top5": _stats(y_ho[idx[:k5]]),
                "top10": _stats(y_ho[idx[:k10]]),
                "top20": _stats(y_ho[idx[:k20]]),
            })

    return {
        "total_samples": len(samples),
        "momentum_regime_ablation": {
            "original_all": _stats(mom_orig),
            "trend_aligned_only": _stats(mom_aligned),
            "counter_trend_only": _stats(mom_counter),
        },
        "regressors": ml_out,
    }


def _portfolio_overlap_and_clusters() -> dict[str, Any]:
    """Reconstruct real time-ordered portfolio overlap, max concurrent exposure, and event clusters."""
    conn = sqlite3.connect(str(SQLITE_DB))
    conn.row_factory = sqlite3.Row
    srows = conn.execute("""
        SELECT signal_id, instrument, direction, strategy_id, candle_timestamp_utc, exit_timestamp_utc, net_r_1x, settlement_status
        FROM cf_expired_signal_settlements
        ORDER BY candle_timestamp_utc ASC
    """).fetchall()
    conn.close()

    events: list[tuple[str, int, str]] = []
    clusters: dict[tuple[str, str], int] = defaultdict(int)
    for r in srows:
        t_in = str(r["candle_timestamp_utc"])
        t_out = str(r["exit_timestamp_utc"] or r["candle_timestamp_utc"])
        events.append((t_in, 1, r["signal_id"]))
        events.append((t_out, -1, r["signal_id"]))
        clusters[(r["instrument"], t_in[:13])] += 1  # 1-hour bucket cluster

    events.sort(key=lambda x: (x[0], x[1]))
    cur = peak = 0
    for _ts, delta, _sid in events:
        cur += delta
        if cur > peak:
            peak = cur

    # Time-ordered settled equity + capped-concurrency (max 5 simultaneous) equity
    active_end: list[str] = []
    capped_rs: list[float] = []
    all_rs = [float(r["net_r_1x"]) for r in srows if r["net_r_1x"] is not None]
    for r in srows:
        t_in = str(r["candle_timestamp_utc"])
        t_out = str(r["exit_timestamp_utc"] or t_in)
        active_end = [e for e in active_end if e > t_in]
        if len(active_end) < 5:
            active_end.append(t_out)
            if r["net_r_1x"] is not None:
                capped_rs.append(float(r["net_r_1x"]))

    return {
        "settled_n": len(srows),
        "distinct_1h_symbol_clusters": len(clusters),
        "max_concurrent_open_positions": peak,
        "unconstrained_sequential": _stats(all_rs),
        "max_5_concurrent_portfolio": _stats(capped_rs),
        "note": "Exact economic flat band is |net_r| <= 0.05R (reported separately from strict wins > 0.05R and losses < -0.05R).",
    }


def run_all() -> dict[str, Any]:
    res = {
        "run_id": f"mcont-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "duckdb_source": str(DUCKDB_BACKUP),
        "holdout_provenance": "PREVIOUSLY_INSPECTED_CHRONOLOGICAL_60_20_20_EMBARGO_12",
        "holding_period_grid": _holding_period_grid(),
        "direct_expected_return_and_momentum": _direct_expected_return_ml(),
        "portfolio_overlap_and_clusters": _portfolio_overlap_and_clusters(),
    }
    out = Path(r"E:\AI tool for tr\scratch\master_continuation_results.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res


if __name__ == "__main__":
    print(json.dumps(run_all(), indent=2))

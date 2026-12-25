"""Master Directive — Specialized LONG vs SHORT AI & Multi-Objective Research.

Reuses the unlocked DuckDB research backup (`430,423` bars) and the exact
chronological 60/20/20 split with 12-bar embargo from Phase 20.2.3.

Tests 12 new causal microstructure / rejection / distribution features
specifically aimed at repairing `SHORT` model quality (baseline AUC 0.4950,
BSS -0.0082) without overfitting or leaking future labels.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import skew, spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import HistGradientBoostingClassifier

try:
    import lightgbm as lgb
    HAS_LGB = True
except Exception:
    HAS_LGB = False

from app.crypto_futures.fast_backtester import (
    precompute_causal_features,
    simulate_slice_fast,
)
from app.crypto_futures.intelligence_20_2_1 import _extract_16
from app.crypto_futures.research_19_1 import _load_candles_duckdb
from app.crypto_futures.strategies import STRATEGY_REGISTRY

DEFAULT_DUCKDB_BACKUP = Path(r"E:\AI tool for tr\data\backups\pre_phase20_1_20261223_202003\research.duckdb")
DEFAULT_SQLITE_DB = Path(r"E:\AI tool for tr\data\sqlite\trading_system.db")

SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT")
TIMEFRAMES = ("H1", "H4")
STRATEGIES = ("CF_TREND_FOLLOWING", "CF_BREAKOUT_RETEST", "CF_PULLBACK_CONTINUATION", "CF_MOMENTUM")
COST_BPS = 15.0  # VIP0 taker + conservative slippage


def _extract_28(direction: str, i: int, candles: list[Any], f: dict[str, np.ndarray], risk_dist: float, is_h4: float) -> list[float] | None:
    base = _extract_16(direction, i, candles, f, risk_dist, is_h4)
    if base is None or i < 52:
        return None
    c = float(f["closes"][i])
    o = float(f["opens"][i])
    h = float(f["highs"][i])
    lo = float(f["lows"][i])
    atr = float(f["atr14"][i])
    rsi_now = float(f["rsi14"][i])
    rsi_prev = float(f["rsi14"][i - 1])
    e50_now = float(f["ema50"][i])
    e50_10 = float(f["ema50"][i - 10])
    if c <= 0 or atr <= 0 or not np.isfinite(e50_10) or e50_10 == 0:
        return None

    rng = max(h - lo, 1e-12)
    upper_wick = (h - max(o, c)) / rng
    lower_wick = (min(o, c) - lo) / rng
    clv = (2.0 * c - h - lo) / rng

    hi20 = float(np.max(f["highs"][i - 20 : i]))
    hi50 = float(np.max(f["highs"][i - 50 : i]))
    failed_bull_bo = 1.0 if (h > hi20 and c < hi20) else 0.0
    dist_20h_atr = (hi20 - c) / atr
    dist_50h_atr = (hi50 - c) / atr

    c6 = float(f["closes"][i - 6])
    c12 = float(f["closes"][i - 12])
    roc6 = (c - c6) / max(c6, 1e-12) * 100.0
    roc12 = (c - c12) / max(c12, 1e-12) * 100.0
    bear_mom_accel = roc6 - roc12
    rsi_ob_fade = max(0.0, rsi_prev - 60.0) * (rsi_prev - rsi_now)
    ema50_slope = (e50_now - e50_10) / abs(e50_10) * 100.0

    last5_c = f["closes"][i - 4 : i + 1]
    last5_o = f["opens"][i - 4 : i + 1]
    consec_red = float(np.sum(last5_c < last5_o))

    last10_c = f["closes"][i - 9 : i + 1]
    last10_o = f["opens"][i - 9 : i + 1]
    last10_v = f["vols"][i - 9 : i + 1]
    red_v = float(np.sum(last10_v[last10_c < last10_o]))
    green_v = float(np.sum(last10_v[last10_c >= last10_o]))
    vol_red_ratio = red_v / max(green_v + red_v, 1e-12)

    rets = np.diff(f["closes"][i - 20 : i + 1]) / np.maximum(f["closes"][i - 20 : i], 1e-12)
    r_skew = float(skew(rets)) if np.all(np.isfinite(rets)) and np.std(rets) > 1e-12 else 0.0

    extra = [
        upper_wick,
        lower_wick,
        failed_bull_bo,
        dist_20h_atr,
        dist_50h_atr,
        bear_mom_accel,
        rsi_ob_fade,
        ema50_slope,
        consec_red,
        vol_red_ratio,
        clv,
        r_skew,
    ]
    return base + extra


def _collect_dataset(duckdb_path: Path) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for sym in SYMBOLS:
        for tf in TIMEFRAMES:
            candles = _load_candles_duckdb(duckdb_path, sym, tf)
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
                    x28 = _extract_28(direction, sig_bar, candles, f, max(rd, entry_px * 0.002), is_h4)
                    if x28 is None or not all(np.isfinite(v) for v in x28):
                        continue
                    net_r = float(t["net_r"])
                    samples.append({
                        "ts_ms": int(candles[eb].open_time_ms),
                        "symbol": sym,
                        "tf": tf,
                        "strategy": sid,
                        "direction": direction,
                        "x16": x28[:16],
                        "x28": x28,
                        "y": 1 if net_r > 0 else 0,
                        "net_r": net_r,
                    })
    samples.sort(key=lambda s: s["ts_ms"])
    return samples


def _platt_calibrate(val_p: np.ndarray, val_y: np.ndarray, ho_p: np.ndarray) -> np.ndarray:
    eps = 1e-6
    vp = np.clip(val_p, eps, 1 - eps)
    hp = np.clip(ho_p, eps, 1 - eps)
    vl = np.log(vp / (1 - vp)).reshape(-1, 1)
    hl = np.log(hp / (1 - hp)).reshape(-1, 1)
    lr = LogisticRegression(C=1.0, max_iter=500)
    lr.fit(vl, val_y)
    return lr.predict_proba(hl)[:, 1]


def _eval_model(
    label: str,
    model: Any,
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    X_va: np.ndarray,
    y_va: np.ndarray,
    X_ho: np.ndarray,
    y_ho: np.ndarray,
    r_ho: np.ndarray,
) -> dict[str, Any]:
    model.fit(X_tr, y_tr)
    p_va = model.predict_proba(X_va)[:, 1]
    p_ho = model.predict_proba(X_ho)[:, 1]
    p_ho_cal = _platt_calibrate(p_va, y_va, p_ho)

    auc = float(roc_auc_score(y_ho, p_ho)) if len(np.unique(y_ho)) > 1 else 0.5
    base_rate = float(np.mean(y_ho))
    brier_ref = float(np.mean((y_ho - base_rate) ** 2))
    brier_raw = float(brier_score_loss(y_ho, p_ho))
    brier_cal = float(brier_score_loss(y_ho, p_ho_cal))
    bss_raw = (1.0 - brier_raw / brier_ref) if brier_ref > 0 else 0.0
    bss_cal = (1.0 - brier_cal / brier_ref) if brier_ref > 0 else 0.0

    rho, rho_p = spearmanr(p_ho, r_ho)
    # Top 10% and Top 20% slices on holdout
    k10 = max(1, int(len(p_ho) * 0.10))
    k20 = max(1, int(len(p_ho) * 0.20))
    idx = np.argsort(-p_ho)
    r10 = r_ho[idx[:k10]]
    r20 = r_ho[idx[:k20]]

    def _dd(arr: np.ndarray) -> float:
        eq = pk = mdd = 0.0
        for x in arr:
            eq += float(x)
            if eq > pk:
                pk = eq
            if pk - eq > mdd:
                mdd = pk - eq
        return round(mdd, 4)

    return {
        "model": label,
        "train_n": int(len(y_tr)),
        "val_n": int(len(y_va)),
        "holdout_n": int(len(y_ho)),
        "holdout_auc": round(auc, 4),
        "brier_raw": round(brier_raw, 5),
        "bss_raw": round(bss_raw, 5),
        "brier_platt": round(brier_cal, 5),
        "bss_platt": round(bss_cal, 5),
        "spearman_r": round(float(rho) if np.isfinite(rho) else 0.0, 4),
        "spearman_p": round(float(rho_p) if np.isfinite(rho_p) else 1.0, 5),
        "top10_n": int(k10),
        "top10_wr_pct": round(float(np.mean(r10 > 0) * 100.0), 2),
        "top10_exp_r": round(float(np.mean(r10)), 4),
        "top10_max_dd_r": _dd(r10),
        "top20_n": int(k20),
        "top20_wr_pct": round(float(np.mean(r20 > 0) * 100.0), 2),
        "top20_exp_r": round(float(np.mean(r20)), 4),
    }


def run_long_short_repair_research(duckdb_path: Path = DEFAULT_DUCKDB_BACKUP) -> dict[str, Any]:
    run_id = f"mres-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    samples = _collect_dataset(duckdb_path)
    results: list[dict[str, Any]] = []

    for direction in ("SHORT", "LONG"):
        ds = [s for s in samples if s["direction"] == direction]
        n = len(ds)
        i_tr = int(n * 0.60)
        i_va = int(n * 0.80)
        emb = 12
        tr = ds[: max(1, i_tr - emb)]
        va = ds[i_tr : max(i_tr + 1, i_va - emb)]
        ho = ds[i_va:]

        X16_tr = np.array([s["x16"] for s in tr], dtype=np.float64)
        X16_va = np.array([s["x16"] for s in va], dtype=np.float64)
        X16_ho = np.array([s["x16"] for s in ho], dtype=np.float64)
        X28_tr = np.array([s["x28"] for s in tr], dtype=np.float64)
        X28_va = np.array([s["x28"] for s in va], dtype=np.float64)
        X28_ho = np.array([s["x28"] for s in ho], dtype=np.float64)
        y_tr = np.array([s["y"] for s in tr], dtype=np.int32)
        y_va = np.array([s["y"] for s in va], dtype=np.int32)
        y_ho = np.array([s["y"] for s in ho], dtype=np.int32)
        r_ho = np.array([s["net_r"] for s in ho], dtype=np.float64)

        if HAS_LGB:
            results.append(_eval_model(
                f"{direction}_LGB_16F_BASELINE",
                lgb.LGBMClassifier(n_estimators=180, learning_rate=0.03, max_depth=4, num_leaves=15, subsample=0.8, colsample_bytree=0.8, random_state=42, verbose=-1),
                X16_tr, y_tr, X16_va, y_va, X16_ho, y_ho, r_ho,
            ))
            results.append(_eval_model(
                f"{direction}_LGB_28F_ENHANCED",
                lgb.LGBMClassifier(n_estimators=180, learning_rate=0.03, max_depth=4, num_leaves=15, subsample=0.8, colsample_bytree=0.8, min_child_samples=40, reg_alpha=1.0, reg_lambda=2.0, random_state=42, verbose=-1),
                X28_tr, y_tr, X28_va, y_va, X28_ho, y_ho, r_ho,
            ))

        results.append(_eval_model(
            f"{direction}_HISTGB_28F_ENHANCED",
            HistGradientBoostingClassifier(max_iter=180, learning_rate=0.03, max_depth=4, min_samples_leaf=40, l2_regularization=2.0, random_state=42),
            X28_tr, y_tr, X28_va, y_va, X28_ho, y_ho, r_ho,
        ))
        results.append(_eval_model(
            f"{direction}_LOGREG_28F_L2",
            make_pipeline(StandardScaler(), LogisticRegression(C=0.25, max_iter=1000)),
            X28_tr, y_tr, X28_va, y_va, X28_ho, y_ho, r_ho,
        ))

    payload = {
        "run_id": run_id,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "duckdb_source": str(duckdb_path),
        "total_samples": len(samples),
        "holdout_provenance": "PREVIOUSLY_INSPECTED_CHRONOLOGICAL_60_20_20_EMBARGO_12",
        "cost_bps": COST_BPS,
        "models": results,
    }
    out_path = Path(r"E:\AI tool for tr\scratch\master_long_short_results.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    out = run_long_short_repair_research()
    print(json.dumps(out, indent=2))

"""Phase 08 — Real DuckDB Specialized LONG & SHORT ML Benchmark (Zero Leakage).

Chronological 60/20/20 split with horizon-aware embargo (`MAX_HOLD = 36` bars).
Compares Base Rate, Logistic, RandomForest, HistGB, LightGBM, XGBoost, River online,
and LightGBM Expected-Return regression on matched LONG, SHORT, and POOLED datasets.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from lightgbm import LGBMClassifier, LGBMRegressor
from river import linear_model as river_lm
from river import preprocessing as river_pp
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from app.crypto_futures.causal_pattern_engine import _atr_array
from app.crypto_futures.directional_ml_engine import (
    FEATURE_NAMES_V8,
    FEATURE_SCHEMA_VERSION,
    ML_ENGINE_VERSION,
    evaluate_probabilistic_metrics,
    extract_causal_feature_vector,
    label_triple_barrier_economic,
)
from app.crypto_futures.research_19_1 import _load_candles_duckdb

DUCKDB_BACKUP = Path(r"E:\AI tool for tr\data\backups\pre_phase20_1_20261223_202003\research.duckdb")
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT")
TIMEFRAMES = ("H1", "H4")
MAX_HOLD = 36
SL_ATR = 1.5
TP_R = 2.0  # > min_reward_risk = 1.80
STEP = 6


def _build_dataset() -> dict[str, Any]:
    rows_x: list[np.ndarray] = []
    rows_ts: list[int] = []
    rows_dir: list[str] = []
    rows_y1: list[int] = []
    rows_r1: list[float] = []
    rows_r2: list[float] = []
    rows_mae: list[float] = []
    rows_mfe: list[float] = []
    rows_ambig: list[int] = []

    for sym in SYMBOLS:
        for tf in TIMEFRAMES:
            candles = _load_candles_duckdb(DUCKDB_BACKUP, sym, tf)
            if len(candles) < 300:
                continue
            opens = np.array([float(c.open) for c in candles], dtype=np.float64)
            highs = np.array([float(c.high) for c in candles], dtype=np.float64)
            lows = np.array([float(c.low) for c in candles], dtype=np.float64)
            closes = np.array([float(c.close) for c in candles], dtype=np.float64)
            vols = np.array([float(c.volume) for c in candles], dtype=np.float64)
            ts_ms = np.array([int(c.close_time_ms) for c in candles], dtype=np.int64)
            atr = _atr_array(highs, lows, closes, 14)

            n = len(closes)
            for i in range(130, n - MAX_HOLD - 2, STEP):
                atr_i = float(atr[i]) if np.isfinite(atr[i]) else 0.0
                if atr_i <= 0:
                    continue
                x = extract_causal_feature_vector(
                    opens[i - 125 : i + 1],
                    highs[i - 125 : i + 1],
                    lows[i - 125 : i + 1],
                    closes[i - 125 : i + 1],
                    vols[i - 125 : i + 1],
                )
                if x is None:
                    continue
                entry_px = float(opens[i + 1])
                risk = atr_i * SL_ATR
                if entry_px <= 0 or risk <= 0:
                    continue
                for direction in ("LONG", "SHORT"):
                    sl_px = entry_px - risk if direction == "LONG" else entry_px + risk
                    tp_px = entry_px + risk * TP_R if direction == "LONG" else entry_px - risk * TP_R
                    l1 = label_triple_barrier_economic(
                        direction=direction, entry_price=entry_px, sl_price=sl_px, tp_price=tp_px,
                        highs=highs, lows=lows, closes=closes, start_idx=i + 1,
                        max_hold_bars=MAX_HOLD, cost_bps_round_trip=15.0,
                    )
                    if l1.get("status") != "RESOLVED":
                        continue
                    cost_r_extra = 15.0 / ((risk / entry_px) * 10_000.0)
                    r2 = float(l1["net_r"]) - cost_r_extra
                    rows_x.append(x)
                    rows_ts.append(int(ts_ms[i]))
                    rows_dir.append(direction)
                    rows_y1.append(int(l1["y_economic_win"]))
                    rows_r1.append(float(l1["net_r"]))
                    rows_r2.append(r2)
                    rows_mae.append(float(l1["mae_r"]))
                    rows_mfe.append(float(l1["mfe_r"]))
                    rows_ambig.append(1 if l1["ambiguous_intrabar"] else 0)

    order = np.argsort(np.asarray(rows_ts, dtype=np.int64))
    return {
        "X": np.asarray(rows_x, dtype=np.float64)[order],
        "ts": np.asarray(rows_ts, dtype=np.int64)[order],
        "dir": np.asarray(rows_dir)[order],
        "y": np.asarray(rows_y1, dtype=np.int32)[order],
        "r1": np.asarray(rows_r1, dtype=np.float64)[order],
        "r2": np.asarray(rows_r2, dtype=np.float64)[order],
        "mae": np.asarray(rows_mae, dtype=np.float64)[order],
        "mfe": np.asarray(rows_mfe, dtype=np.float64)[order],
        "ambig": np.asarray(rows_ambig, dtype=np.int32)[order],
    }


def _eval_split(X: np.ndarray, y: np.ndarray, r1: np.ndarray, r2: np.ndarray, mae: np.ndarray, mfe: np.ndarray, ambig: np.ndarray, label: str) -> dict[str, Any]:
    n = len(y)
    # Chronological 60/20/20 with embargo gap
    tr_end = int(n * 0.60)
    va_start = min(n, tr_end + 36)
    va_end = int(n * 0.80)
    te_start = min(n, va_end + 36)

    Xtr, ytr, rtr = X[:tr_end], y[:tr_end], r1[:tr_end]
    Xte, yte, r1te, r2te = X[te_start:], y[te_start:], r1[te_start:], r2[te_start:]
    if len(Xtr) < 100 or len(Xte) < 50:
        return {"status": "INSUFFICIENT_DATA", "n_total": n}

    base_p = float(np.mean(ytr))
    models: dict[str, np.ndarray] = {
        "BASE_RATE": np.full(len(yte), base_p, dtype=np.float64),
    }

    lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=300, C=0.5))
    lr.fit(Xtr, ytr)
    models["LOGISTIC_REG"] = lr.predict_proba(Xte)[:, 1]

    rf = RandomForestClassifier(n_estimators=120, max_depth=6, min_samples_leaf=25, random_state=42, n_jobs=1)
    rf.fit(Xtr, ytr)
    models["RANDOM_FOREST"] = rf.predict_proba(Xte)[:, 1]

    hgb = HistGradientBoostingClassifier(max_iter=100, max_depth=4, learning_rate=0.05, random_state=42)
    hgb.fit(Xtr, ytr)
    models["HIST_GB"] = hgb.predict_proba(Xte)[:, 1]

    lgbm = LGBMClassifier(n_estimators=120, max_depth=4, num_leaves=15, learning_rate=0.04, min_child_samples=40, subsample=0.8, colsample_bytree=0.8, random_state=42, verbose=-1, n_jobs=1)
    lgbm.fit(Xtr, ytr)
    models["LIGHTGBM_CLF"] = lgbm.predict_proba(Xte)[:, 1]

    xgb = XGBClassifier(n_estimators=120, max_depth=4, learning_rate=0.04, subsample=0.8, colsample_bytree=0.8, eval_metric="logloss", random_state=42, n_jobs=1)
    xgb.fit(Xtr, ytr)
    models["XGBOOST_CLF"] = xgb.predict_proba(Xte)[:, 1]

    # River prequential online logistic (strictly predict BEFORE learn!)
    rv = river_pp.StandardScaler() | river_lm.LogisticRegression()
    for xi, yi in zip(Xtr, ytr):
        rv.learn_one({f"f{k}": float(xi[k]) for k in range(xi.shape[0])}, int(yi))
    rv_probs = []
    for xi, yi in zip(Xte, yte):
        xd = {f"f{k}": float(xi[k]) for k in range(xi.shape[0])}
        p_raw = rv.predict_proba_one(xd).get(True, 0.5)
        rv_probs.append(float(p_raw))
        rv.learn_one(xd, int(yi))
    models["RIVER_ONLINE"] = np.asarray(rv_probs, dtype=np.float64)

    # Direct Expected Return regression (LightGBM)
    lgb_r = LGBMRegressor(n_estimators=120, max_depth=4, num_leaves=15, learning_rate=0.04, min_child_samples=40, random_state=42, verbose=-1, n_jobs=1)
    lgb_r.fit(Xtr, rtr)
    pred_er = lgb_r.predict(Xte)
    sp_corr, sp_p = spearmanr(pred_er, r1te)
    k20 = max(1, int(len(r1te) * 0.20))
    top_er_idx = np.argsort(-pred_er)[:k20]

    # Top feature importances from LGBM_CLF (gain)
    imp = sorted(zip(FEATURE_NAMES_V8, lgbm.feature_importances_.tolist()), key=lambda kv: -kv[1])[:6]

    return {
        "label": label,
        "n_total": int(n),
        "n_train": int(len(Xtr)),
        "n_test": int(len(Xte)),
        "embargo_gap_samples": 36,
        "ambiguous_intrabar_pct": round(float(np.mean(ambig) * 100.0), 2),
        "mean_mae_r": round(float(np.mean(mae[te_start:])), 3),
        "p90_mae_r": round(float(np.percentile(mae[te_start:], 90)), 3),
        "mean_mfe_r": round(float(np.mean(mfe[te_start:])), 3),
        "test_all_exp_r_1x": round(float(np.mean(r1te)), 4),
        "test_all_exp_r_2x": round(float(np.mean(r2te)), 4),
        "classifiers_1x": {m: evaluate_probabilistic_metrics(yte, p, r1te) for m, p in models.items()},
        "classifiers_2x_top20_exp_r": {
            m: round(float(np.mean(r2te[np.argsort(-p)[:k20]])), 4) for m, p in models.items()
        },
        "expected_r_regressor": {
            "model": "LGBMRegressor",
            "spearman_corr": round(float(sp_corr), 4) if np.isfinite(sp_corr) else 0.0,
            "spearman_p": round(float(sp_p), 4) if np.isfinite(sp_p) else 1.0,
            "top20_exp_r_1x": round(float(np.mean(r1te[top_er_idx])), 4),
            "top20_exp_r_2x": round(float(np.mean(r2te[top_er_idx])), 4),
            "top20_wr_pct": round(float(np.mean(yte[top_er_idx]) * 100.0), 2),
        },
        "top_features_lgbm": [{"feature": f, "importance": int(v)} for f, v in imp],
    }


def run_phase08_research() -> dict[str, Any]:
    ds = _build_dataset()
    l_mask = ds["dir"] == "LONG"
    s_mask = ds["dir"] == "SHORT"

    # Pooled adds direction sign (+1/-1) as feature 17
    dir_feat = np.where(l_mask, 1.0, -1.0).reshape(-1, 1)
    X_pool = np.hstack([ds["X"], dir_feat])

    out = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "version": ML_ENGINE_VERSION,
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "feature_count_directional": len(FEATURE_NAMES_V8),
        "total_samples": int(len(ds["y"])),
        "long_samples": int(np.sum(l_mask)),
        "short_samples": int(np.sum(s_mask)),
        "LONG_SPECIALIZED": _eval_split(
            ds["X"][l_mask], ds["y"][l_mask], ds["r1"][l_mask], ds["r2"][l_mask],
            ds["mae"][l_mask], ds["mfe"][l_mask], ds["ambig"][l_mask], "LONG_SPECIALIZED",
        ),
        "SHORT_SPECIALIZED": _eval_split(
            ds["X"][s_mask], ds["y"][s_mask], ds["r1"][s_mask], ds["r2"][s_mask],
            ds["mae"][s_mask], ds["mfe"][s_mask], ds["ambig"][s_mask], "SHORT_SPECIALIZED",
        ),
        "POOLED_WITH_DIRECTION": _eval_split(
            X_pool, ds["y"], ds["r1"], ds["r2"],
            ds["mae"], ds["mfe"], ds["ambig"], "POOLED_WITH_DIRECTION",
        ),
    }
    Path(r"E:\AI tool for tr\scratch\phase08_ml_research.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(run_phase08_research(), indent=2))

"""Phase 20.2.2 Bounded Optuna ML Optimization, Decile Ranking Audit & Calibration Repair.

Strictly causal, zero look-ahead, zero holdout tuning, zero auto-promotion:
- Bounded Optuna search (12 trials/model, fixed seed=42) on validation fold ONLY.
- Untouched final 20% holdout evaluated once after parameters are frozen.
- Precision@K & quartile monotonicity audit on LightGBM + HistGB predictions.
- Regularized Platt Calibration vs Base-Rate on untouched holdout.
- Persists full evidence in SQLite `cf_phase20_2_2_research`.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import optuna
from lightgbm import LGBMClassifier
from scipy import stats as sp_stats
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.crypto_futures.fast_backtester import precompute_causal_features, simulate_slice_fast
from app.crypto_futures.intelligence_20_2_1 import FEATURES_16, _extract_16
from app.crypto_futures.research_19_1 import _load_candles_duckdb
from app.crypto_futures.strategies import STRATEGY_REGISTRY
from app.persistence.sqlite_store import SQLiteStore

optuna.logging.set_verbosity(optuna.logging.WARNING)

PHASE20_2_2_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_phase20_2_2_research (
    run_id TEXT PRIMARY KEY,
    created_at_utc TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    summary_json TEXT NOT NULL
);
"""


def compute_ranking_quartiles(probs: np.ndarray, y_true: np.ndarray, net_r: np.ndarray) -> list[dict[str, Any]]:
    """Evaluate ranking monotonicity across 4 probability quartiles (Q1 lowest -> Q4 highest)."""
    if len(probs) < 40:
        return []
    edges = np.quantile(probs, [0.0, 0.25, 0.50, 0.75, 1.0])
    out: list[dict[str, Any]] = []
    for idx in range(4):
        lo, hi = edges[idx], edges[idx + 1]
        mask = (probs >= lo) & (probs < hi if idx < 3 else probs <= hi)
        if not np.any(mask):
            continue
        out.append({
            "quartile": f"Q{idx + 1}",
            "n": int(np.sum(mask)),
            "avg_prob": round(float(np.mean(probs[mask])), 4),
            "win_rate_pct": round(float(np.mean(y_true[mask]) * 100.0), 2),
            "expectancy_r": round(float(np.mean(net_r[mask])), 4),
        })
    return out


def _eval_with_calibration(
    name: str,
    p_val: np.ndarray,
    y_val: np.ndarray,
    p_ho: np.ndarray,
    y_ho: np.ndarray,
    r_ho: np.ndarray,
    base_rate: float,
) -> dict[str, Any]:
    p_ho = np.clip(p_ho, 1e-4, 1 - 1e-4)
    p_val = np.clip(p_val, 1e-4, 1 - 1e-4)
    base_brier = float(brier_score_loss(y_ho, np.full(len(y_ho), base_rate)))
    raw_brier = float(brier_score_loss(y_ho, p_ho))
    raw_bss = 1.0 - (raw_brier / max(base_brier, 1e-12))

    # Fit Platt calibrator strictly on validation fold (NEVER on holdout!)
    cal = make_pipeline(StandardScaler(), LogisticRegression(alpha=5.0, max_iter=500))
    cal.fit(p_val.reshape(-1, 1), y_val)
    p_cal = np.clip(cal.predict_proba(p_ho.reshape(-1, 1))[:, 1], 1e-4, 1 - 1e-4)
    cal_brier = float(brier_score_loss(y_ho, p_cal))
    cal_bss = 1.0 - (cal_brier / max(base_brier, 1e-12))

    # Rank correlation with realized net_r
    spearman_r, spearman_p = sp_stats.spearmanr(p_ho, r_ho)
    # Top-10% precision/expectancy
    k10 = max(20, int(len(p_ho) * 0.10))
    top_idx = np.argsort(p_ho)[-k10:]

    return {
        "model": name,
        "holdout_n": int(len(y_ho)),
        "roc_auc": round(float(roc_auc_score(y_ho, p_ho)), 4),
        "pr_auc": round(float(average_precision_score(y_ho, p_ho)), 4),
        "raw_brier": round(raw_brier, 4),
        "raw_brier_skill": round(raw_bss, 4),
        "platt_cal_brier": round(cal_brier, 4),
        "platt_cal_brier_skill": round(cal_bss, 4),
        "log_loss": round(float(log_loss(y_ho, p_cal)), 4),
        "spearman_prob_vs_net_r": round(float(spearman_r), 4),
        "spearman_p": round(float(spearman_p), 5),
        "top_10pct_n": int(k10),
        "top_10pct_wr_pct": round(float(np.mean(y_ho[top_idx]) * 100.0), 2),
        "top_10pct_exp_r": round(float(np.mean(r_ho[top_idx])), 4),
        "quartiles": compute_ranking_quartiles(p_ho, y_ho, r_ho),
        "bss_positive": bool(cal_bss > 0.0),
    }


def run_phase20_2_2_suite(*, duckdb_path: Path, sqlite_path: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    now_iso = datetime.now(UTC).isoformat()

    xs: list[list[float]] = []
    ys: list[int] = []
    rs: list[float] = []
    e_ms: list[int] = []
    ds_parts: list[str] = []

    for sym in ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"):
        for tf in ("H1", "H4"):
            candles = _load_candles_duckdb(duckdb_path, sym, tf)
            if len(candles) < 500:
                continue
            ds_parts.append(f"{sym}:{tf}:{len(candles)}")
            feats = precompute_causal_features(candles)
            is_h4 = 1.0 if tf == "H4" else 0.0
            for sid in ("CF_TREND_FOLLOWING", "CF_BREAKOUT_RETEST", "CF_PULLBACK_CONTINUATION", "CF_MOMENTUM"):
                bp = dict(getattr(STRATEGY_REGISTRY.get(sid), "default_params", None) or {})
                tr = simulate_slice_fast(sid, candles, feats, start_idx=65, end_idx=len(candles) - 2, params=bp)
                for t in tr:
                    eb = int(t["entry_bar"])
                    sig_bar = eb - 1
                    entry_px = float(feats["opens"][eb])
                    sl_px = float(t.get("sl") or entry_px * 0.99)
                    rd = abs(entry_px - sl_px) if sl_px > 0 else float(feats["atr14"][sig_bar]) * 1.6
                    row = _extract_16(str(t["direction"]), sig_bar, candles, feats, max(rd, entry_px * 0.002), is_h4)
                    if row is None:
                        continue
                    xs.append(row)
                    ys.append(1 if float(t["net_r"]) > 0 else 0)
                    rs.append(float(t["net_r"]))
                    e_ms.append(int(candles[eb].open_time_ms))

    order = np.argsort(np.array(e_ms, dtype=np.int64))
    X = np.array(xs, dtype=np.float64)[order]
    y = np.array(ys, dtype=np.int32)[order]
    r_net = np.array(rs, dtype=np.float64)[order]
    n = len(y)
    s1, s2 = int(n * 0.60), int(n * 0.80)
    X_tr, y_tr = X[:s1], y[:s1]
    X_val, y_val = X[s1 + 12 : s2], y[s1 + 12 : s2]
    X_ho, y_ho, r_ho = X[s2 + 12 :], y[s2 + 12 :], r_net[s2 + 12 :]
    base_rate = float(np.mean(y_tr))
    base_exp = float(np.mean(r_ho))

    # Bounded Optuna LightGBM (12 trials, optimizes validation log_loss — NEVER sees holdout!)
    def _lgb_obj(trial: optuna.Trial) -> float:
        m = LGBMClassifier(
            n_estimators=trial.suggest_int("n_estimators", 60, 180, step=30),
            max_depth=trial.suggest_int("max_depth", 2, 5),
            num_leaves=trial.suggest_int("num_leaves", 4, 20),
            learning_rate=trial.suggest_float("learning_rate", 0.01, 0.08, log=True),
            min_child_samples=trial.suggest_int("min_child_samples", 40, 160),
            reg_lambda=trial.suggest_float("reg_lambda", 1.0, 20.0, log=True),
            subsample_for_bin=20000,
            random_state=42,
            verbose=-1,
        )
        m.fit(X_tr, y_tr)
        pv = np.clip(m.predict_proba(X_val)[:, 1], 1e-4, 1 - 1e-4)
        return float(log_loss(y_val, pv))

    st_lgb = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=42))
    st_lgb.optimize(_lgb_obj, n_trials=12)
    best_lgb = LGBMClassifier(**st_lgb.best_params, random_state=42, verbose=-1)
    best_lgb.fit(X_tr, y_tr)
    lgb_eval = _eval_with_calibration(
        "OPTUNA_LIGHTGBM_16F",
        best_lgb.predict_proba(X_val)[:, 1], y_val,
        best_lgb.predict_proba(X_ho)[:, 1], y_ho, r_ho, base_rate,
    )
    lgb_eval["best_params"] = st_lgb.best_params
    lgb_eval["best_val_log_loss"] = round(float(st_lgb.best_value), 4)

    # Bounded Optuna HistGB (12 trials, optimizes validation log_loss — NEVER sees holdout!)
    def _hgb_obj(trial: optuna.Trial) -> float:
        m = HistGradientBoostingClassifier(
            max_iter=trial.suggest_int("max_iter", 60, 180, step=30),
            max_depth=trial.suggest_int("max_depth", 2, 5),
            learning_rate=trial.suggest_float("learning_rate", 0.01, 0.08, log=True),
            min_samples_leaf=trial.suggest_int("min_samples_leaf", 40, 160),
            l2_regularization=trial.suggest_float("l2_regularization", 1.0, 20.0, log=True),
            random_state=42,
        )
        m.fit(X_tr, y_tr)
        pv = np.clip(m.predict_proba(X_val)[:, 1], 1e-4, 1 - 1e-4)
        return float(log_loss(y_val, pv))

    st_hgb = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=42))
    st_hgb.optimize(_hgb_obj, n_trials=12)
    best_hgb = HistGradientBoostingClassifier(**st_hgb.best_params, random_state=42)
    best_hgb.fit(X_tr, y_tr)
    hgb_eval = _eval_with_calibration(
        "OPTUNA_HIST_GB_16F",
        best_hgb.predict_proba(X_val)[:, 1], y_val,
        best_hgb.predict_proba(X_ho)[:, 1], r_ho if False else y_ho, r_ho, base_rate,
    )
    hgb_eval["best_params"] = st_hgb.best_params
    hgb_eval["best_val_log_loss"] = round(float(st_hgb.best_value), 4)

    # Top feature importances from LightGBM
    imps = sorted(
        [{"feature": FEATURES_16[i], "importance": int(best_lgb.feature_importances_[i])} for i in range(len(FEATURES_16))],
        key=lambda x: -x["importance"],
    )

    ds_hash = "p2022-" + hashlib.sha256("|".join(ds_parts).encode("utf-8")).hexdigest()[:12]
    run_id = f"p2022-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    summary = {
        "run_id": run_id,
        "created_at_utc": now_iso,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "dataset_version": ds_hash,
        "total_samples": n,
        "optuna_trials_per_model": 12,
        "baseline_holdout_exp_r": round(base_exp, 4),
        "baseline_holdout_wr_pct": round(float(np.mean(y_ho) * 100.0), 2),
        "models": [lgb_eval, hgb_eval],
        "top_lgb_features": imps[:8],
        "qlib_status": "BLOCKED_NO_PYTHON_3_11_RUNTIME",
        "rd_agent_status": "BLOCKED_NO_PYTHON_3_11_RUNTIME",
        "win_rate_target_70_80_status": "TARGET_NOT_ACHIEVED",
        "auto_promotion_applied": False,
    }

    sq = SQLiteStore(sqlite_path)
    c = sq._connect()
    try:
        c.executescript(PHASE20_2_2_SCHEMA_SQL)
    finally:
        c.close()
    with sq.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cf_phase20_2_2_research (run_id, created_at_utc, dataset_version, summary_json) VALUES (?, ?, ?, ?)",
            (run_id, now_iso, ds_hash, json.dumps(summary)),
        )
    return summary

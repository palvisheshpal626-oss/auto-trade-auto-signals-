"""Phase 11 — Real DuckDB Out-of-Fold Stacking, Soft Voting & Meta-Label Opportunity Cost.

Strictly chronological, zero in-sample stacking leakage:
- Generates Level-0 OOF predictions across chronological slices with 36-sample embargo.
- Trains Level-1 Logistic meta-learner ONLY on OOF predictions.
- Compares Base Rate, Individual Models, Equal Soft Vote, and OOF Stacking.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from lightgbm import LGBMClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from app.crypto_futures.directional_ml_engine import evaluate_probabilistic_metrics
from app.crypto_futures.ensemble_meta_engine import (
    ENSEMBLE_VERSION,
    evaluate_meta_label_opportunity_cost,
)
from app.crypto_futures.phase08_ml_research import _build_dataset


def _fit_base_models(Xtr: np.ndarray, ytr: np.ndarray) -> dict[str, Any]:
    lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=300, C=0.5))
    lr.fit(Xtr, ytr)
    rf = RandomForestClassifier(n_estimators=100, max_depth=6, min_samples_leaf=30, random_state=42, n_jobs=1)
    rf.fit(Xtr, ytr)
    hgb = HistGradientBoostingClassifier(max_iter=90, max_depth=4, learning_rate=0.05, random_state=42)
    hgb.fit(Xtr, ytr)
    lgb = LGBMClassifier(n_estimators=100, max_depth=4, num_leaves=15, learning_rate=0.04, min_child_samples=40, subsample=0.8, colsample_bytree=0.8, random_state=42, verbose=-1, n_jobs=1)
    lgb.fit(Xtr, ytr)
    xgb = XGBClassifier(n_estimators=100, max_depth=4, learning_rate=0.04, subsample=0.8, colsample_bytree=0.8, eval_metric="logloss", random_state=42, n_jobs=1)
    xgb.fit(Xtr, ytr)
    return {"LR": lr, "RF": rf, "HGB": hgb, "LGB": lgb, "XGB": xgb}


def run_phase11_research() -> dict[str, Any]:
    ds = _build_dataset()
    dir_f = np.where(ds["dir"] == "LONG", 1.0, -1.0).reshape(-1, 1)
    X = np.hstack([ds["X"], dir_f])
    y = ds["y"]
    r1 = ds["r1"]
    r2 = ds["r2"]
    n = len(y)
    emb = 36

    # Chronological splits:
    # 0..40%: base fold 0 train -> predict OOF 40..60% (after emb)
    # 0..60%: base fold 1 train -> predict OOF 60..80% (after emb)
    # Meta-learner trains ONLY on OOF [40..80%], evaluates on isolated TEST [80%+emb .. 100%]
    i40, i60, i80 = int(n * 0.40), int(n * 0.60), int(n * 0.80)
    names = ["LR", "RF", "HGB", "LGB", "XGB"]

    m0 = _fit_base_models(X[:i40], y[:i40])
    oof1_s, oof1_e = i40 + emb, i60
    p_oof1 = np.column_stack([m0[k].predict_proba(X[oof1_s:oof1_e])[:, 1] for k in names])

    m1 = _fit_base_models(X[:i60], y[:i60])
    oof2_s, oof2_e = i60 + emb, i80
    p_oof2 = np.column_stack([m1[k].predict_proba(X[oof2_s:oof2_e])[:, 1] for k in names])

    X_meta_tr = np.vstack([p_oof1, p_oof2])
    y_meta_tr = np.concatenate([y[oof1_s:oof1_e], y[oof2_s:oof2_e]])

    # Final base models trained on 0..80% to predict TEST [80%+emb .. 100%]
    mf = _fit_base_models(X[:i80], y[:i80])
    te_s = i80 + emb
    X_te = X[te_s:]
    y_te, r1_te, r2_te = y[te_s:], r1[te_s:], r2[te_s:]
    p_te = np.column_stack([mf[k].predict_proba(X_te)[:, 1] for k in names])

    # Level-1 OOF Stacking Meta-Learner
    meta = make_pipeline(StandardScaler(), LogisticRegression(max_iter=300, C=0.25))
    meta.fit(X_meta_tr, y_meta_tr)
    p_stack = meta.predict_proba(p_te)[:, 1]

    # Equal soft vote across compatible economic-win probabilities
    p_soft = np.mean(p_te, axis=1)
    p_std = np.std(p_te, axis=1)

    # Prediction correlation matrix on TEST
    corr = np.corrcoef(p_te.T)
    corr_dict = {names[i]: {names[j]: round(float(corr[i, j]), 3) for j in range(len(names))} for i in range(len(names))}

    all_preds = {names[i]: p_te[:, i] for i in range(len(names))}
    all_preds["SOFT_VOTE_EQUAL"] = p_soft
    all_preds["OOF_STACKING_META"] = p_stack
    all_preds["BASE_RATE"] = np.full(len(y_te), float(np.mean(y[:i80])))

    k20 = max(1, int(len(y_te) * 0.20))
    ac_stack = np.zeros(len(y_te), dtype=bool)
    ac_stack[np.argsort(-p_stack)[:k20]] = True
    ac_soft = np.zeros(len(y_te), dtype=bool)
    ac_soft[np.argsort(-p_soft)[:k20]] = True

    out = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "version": ENSEMBLE_VERSION,
        "n_total": int(n),
        "n_oof_meta_train": int(len(y_meta_tr)),
        "n_test": int(len(y_te)),
        "embargo_gap": emb,
        "mean_model_prob_std": round(float(np.mean(p_std)), 4),
        "prediction_correlation_matrix": corr_dict,
        "models_1x": {k: evaluate_probabilistic_metrics(y_te, p, r1_te) for k, p in all_preds.items()},
        "models_2x_top20_exp_r": {k: round(float(np.mean(r2_te[np.argsort(-p)[:k20]])), 4) for k, p in all_preds.items()},
        "meta_opportunity_cost_stack_top20": evaluate_meta_label_opportunity_cost(y_te, r1_te, ac_stack),
        "meta_opportunity_cost_soft_top20": evaluate_meta_label_opportunity_cost(y_te, r1_te, ac_soft),
    }
    Path(r"E:\AI tool for tr\scratch\phase11_ensemble_research.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(run_phase11_research(), indent=2))

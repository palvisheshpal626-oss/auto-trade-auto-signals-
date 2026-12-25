"""Phase 12 — Real DuckDB Chronological Probability Calibration & Break-Even Ablation.

Strict 3-way split with 36-sample embargo:
- Train: 0..55%
- Calibrate (Platt / Isotonic): 55%+emb .. 75%
- Evaluate (isolated): 75%+emb .. 100%
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.crypto_futures.calibration_engine import (
    CALIBRATION_VERSION,
    compute_break_even_probability,
    compute_calibration_metrics,
    fit_eval_isotonic,
    fit_eval_platt,
)
from app.crypto_futures.phase08_ml_research import _build_dataset


def _eval_dir(X: np.ndarray, y: np.ndarray, r1: np.ndarray, label: str) -> dict[str, Any]:
    n = len(y)
    emb = 36
    i55, i75 = int(n * 0.55), int(n * 0.75)
    X_tr, y_tr = X[:i55], y[:i55]
    X_cal, y_cal = X[i55 + emb : i75], y[i55 + emb : i75]
    X_ev, y_ev, r_ev = X[i75 + emb :], y[i75 + emb :], r1[i75 + emb :]

    clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=300))
    clf.fit(X_tr, y_tr)
    p_cal = clf.predict_proba(X_cal)[:, 1]
    p_ev = clf.predict_proba(X_ev)[:, 1]
    ref = float(np.mean(y_tr))

    avg_w = float(np.mean(r_ev[y_ev == 1])) if np.any(y_ev == 1) else 2.0
    avg_l = float(abs(np.mean(r_ev[y_ev == 0]))) if np.any(y_ev == 0) else 1.0
    be = compute_break_even_probability(avg_gross_win_r=avg_w, avg_gross_loss_r=avg_l, expected_cost_r=0.0)

    return {
        "label": label,
        "n_train": int(len(y_tr)),
        "n_cal": int(len(y_cal)),
        "n_eval": int(len(y_ev)),
        "train_base_rate": round(ref, 4),
        "eval_obs_rate": round(float(np.mean(y_ev)), 4),
        "eval_avg_win_net_r": round(avg_w, 4),
        "eval_avg_loss_net_r": round(avg_l, 4),
        "break_even_probability": be["p_break_even"],
        "uncalibrated": compute_calibration_metrics(y_ev, p_ev, ref_base_rate=ref),
        "base_rate": compute_calibration_metrics(y_ev, np.full(len(y_ev), ref), ref_base_rate=ref),
        "platt": fit_eval_platt(p_cal, y_cal, p_ev, y_ev, ref),
        "isotonic": fit_eval_isotonic(p_cal, y_cal, p_ev, y_ev, ref),
    }


def run_phase12_research() -> dict[str, Any]:
    ds = _build_dataset()
    lm = ds["dir"] == "LONG"
    sm = ds["dir"] == "SHORT"
    X_pool = np.hstack([ds["X"], np.where(lm, 1.0, -1.0).reshape(-1, 1)])
    out = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "version": CALIBRATION_VERSION,
        "total_samples": int(len(ds["y"])),
        "LONG": _eval_dir(ds["X"][lm], ds["y"][lm], ds["r1"][lm], "LONG"),
        "SHORT": _eval_dir(ds["X"][sm], ds["y"][sm], ds["r1"][sm], "SHORT"),
        "POOLED": _eval_dir(X_pool, ds["y"], ds["r1"], "POOLED"),
    }
    Path(r"E:\AI tool for tr\scratch\phase12_calibration_research.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(run_phase12_research(), indent=2))

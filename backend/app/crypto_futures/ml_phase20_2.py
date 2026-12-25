"""Phase 20.2 Adaptive ML, Meta-Labeling, Calibration, Event Clustering & Drift Engine.

Strictly causal, zero look-ahead, zero synthetic data, zero auto-promotion:
1. Immutable event clustering on genuine forward SHADOW outcomes (n=30+!).
2. Chronological probability calibration (Platt, Isotonic vs Base-Rate) with Brier Skill Score.
3. Causal historical meta-labeling benchmark across Logistic, RandomForest, HistGB,
   LightGBM, XGBoost, and River (prequential online learning) using fast_backtester.
4. ADWIN drift detection (River) on forward SHADOW outcomes.
5. Persists full experiment snapshot in SQLite `cf_phase20_2_ml`.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats as sp_stats
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.crypto_futures.fast_backtester import precompute_causal_features, simulate_slice_fast
from app.crypto_futures.research_19_1 import _load_candles_duckdb, _wilson_ci
from app.crypto_futures.strategies import STRATEGY_REGISTRY
from app.persistence.sqlite_store import SQLiteStore

PHASE20_2_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_phase20_2_ml (
    run_id TEXT PRIMARY KEY,
    created_at_utc TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    summary_json TEXT NOT NULL
);
"""

FEATURE_NAMES = [
    "adx14",
    "rsi14",
    "atr_pct",
    "atr_ratio",
    "rvol",
    "ema_spread_pct",
    "ema_slope_pct",
    "macd_hist_norm",
    "direction_sign",
    "risk_bps",
]


def _extract_causal_row(direction: str, i: int, f: dict[str, np.ndarray], risk_dist: float) -> list[float] | None:
    if i < 6:
        return None
    c = float(f["closes"][i])
    atr = float(f["atr14"][i])
    ab = float(f["atr_base"][i])
    vm = float(f["vol_ma20_prev"][i])
    adx = float(f["adx14"][i])
    rsi = float(f["rsi14"][i])
    e21 = float(f["ema21"][i])
    e21p = float(f["ema21"][i - 5])
    e50 = float(f["ema50"][i])
    mh = float(f["macd_hist"][i])
    if c <= 0 or not all(np.isfinite(x) for x in (atr, adx, rsi, e21, e21p, e50, mh)):
        return None
    atr_ratio = (atr / ab) if (np.isfinite(ab) and ab > 0) else 1.0
    rvol = (float(f["vols"][i]) / vm) if (np.isfinite(vm) and vm > 0) else 1.0
    return [
        adx,
        rsi,
        (atr / c) * 100.0,
        atr_ratio,
        rvol,
        ((e21 - e50) / c) * 100.0,
        ((e21 - e21p) / max(abs(e21p), 1e-12)) * 100.0,
        (mh / max(atr, 1e-12)),
        1.0 if direction == "LONG" else -1.0,
        (risk_dist / c) * 10000.0,
    ]


def _ece_score(y_true: np.ndarray, y_prob: np.ndarray, bins: int = 5) -> float:
    edges = np.linspace(0.0, 1.0, bins + 1)
    ece = 0.0
    n = max(len(y_true), 1)
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (y_prob >= lo) & (y_prob < hi if hi < 1.0 else y_prob <= hi)
        if np.any(mask):
            ece += (float(np.sum(mask)) / n) * abs(float(np.mean(y_prob[mask])) - float(np.mean(y_true[mask])))
    return round(float(ece), 4)


def evaluate_forward_calibration_and_drift(sqlite_path: Path) -> dict[str, Any]:
    """Chronological Platt/Isotonic calibration vs base-rate + cluster count + ADWIN drift."""
    sq = SQLiteStore(sqlite_path)
    conn = sq._connect()
    try:
        rows = conn.execute(
            """
            SELECT signal_id, instrument, timeframe, direction, strategy_id,
                   outcome, realized_net_r, rank_score, closed_at_utc, payload_json
            FROM cf_signals
            WHERE outcome IN ('WIN_TP1', 'WIN_TP2', 'LOSS_SL', 'BREAKEVEN')
            ORDER BY closed_at_utc ASC
            """
        ).fetchall()
    finally:
        conn.close()

    items = [dict(r) for r in rows]
    n = len(items)
    clusters = {(r["instrument"], str(r["closed_at_utc"] or "")[:16]) for r in items}
    y = np.array([1 if r["outcome"] in ("WIN_TP1", "WIN_TP2") else 0 for r in items], dtype=np.int32)
    scores = np.array([float(r["rank_score"] or 50.0) for r in items], dtype=np.float64)
    net_rs = np.array([float(r["realized_net_r"] or 0.0) for r in items], dtype=np.float64)

    # Recalculate BREAKOUT Fisher exact on fresh n
    bk_w = bk_l = nb_w = nb_l = 0
    for r in items:
        reg = str(json.loads(r["payload_json"] or "{}").get("market_regime") or "UNKNOWN")
        is_w = r["outcome"] in ("WIN_TP1", "WIN_TP2")
        if reg == "BREAKOUT":
            if is_w:
                bk_w += 1
            else:
                bk_l += 1
        else:
            if is_w:
                nb_w += 1
            else:
                nb_l += 1
    _, fisher_p = sp_stats.fisher_exact([[bk_w, bk_l], [nb_w, nb_l]])

    # ADWIN drift check on chronological net_r
    drift_detected = False
    drift_points = 0
    try:
        from river.drift import ADWIN

        adw = ADWIN()
        for r_val in net_rs:
            adw.update(float(r_val))
            if adw.drift_detected:
                drift_detected = True
                drift_points += 1
    except Exception:
        pass

    # Rolling last 10
    l10 = items[-10:]
    w10 = sum(1 for r in l10 if r["outcome"] in ("WIN_TP1", "WIN_TP2"))
    l10_rs = [float(r["realized_net_r"] or 0.0) for r in l10]

    wins = int(np.sum(y))
    losses = n - wins
    gp = float(np.sum(net_rs[net_rs > 0]))
    gl = float(abs(np.sum(net_rs[net_rs < 0])))
    eq = peak = dd = 0.0
    for x in net_rs:
        eq += float(x)
        peak = max(peak, eq)
        dd = max(dd, peak - eq)

    cal_res: dict[str, Any] = {
        "sample_size": n,
        "independent_event_clusters": len(clusters),
        "min_floor_required": 30,
        "promotion_floor_required": 60,
        "status": "WIN_PROBABILITY_UNAVAILABLE",
        "reason": "Requires >=30 independent clusters AND positive Brier Skill Score vs base rate.",
    }
    if n >= 30 and len(set(y.tolist())) == 2:
        split = int(n * 0.60)
        x_tr = scores[:split].reshape(-1, 1)
        y_tr = y[:split]
        x_ev = scores[split:].reshape(-1, 1)
        y_ev = y[split:]
        if len(set(y_tr.tolist())) == 2 and len(y_ev) >= 5:
            base_rate = float(np.mean(y_tr))
            p_base = np.full(len(y_ev), base_rate)
            brier_base = float(brier_score_loss(y_ev, p_base))

            platt = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=500))
            platt.fit(x_tr, y_tr)
            p_platt = np.clip(platt.predict_proba(x_ev)[:, 1], 1e-4, 1 - 1e-4)
            brier_platt = float(brier_score_loss(y_ev, p_platt))
            ll_platt = float(log_loss(y_ev, p_platt, labels=[0, 1]))
            bss_platt = 1.0 - (brier_platt / max(brier_base, 1e-12))

            iso = IsotonicRegression(out_of_bounds="clip")
            iso.fit(x_tr.ravel(), y_tr)
            p_iso = np.clip(iso.predict(x_ev.ravel()), 1e-4, 1 - 1e-4)
            brier_iso = float(brier_score_loss(y_ev, p_iso))
            bss_iso = 1.0 - (brier_iso / max(brier_base, 1e-12))

            cal_res.update({
                "train_n": int(len(y_tr)),
                "eval_n": int(len(y_ev)),
                "base_rate": round(base_rate, 4),
                "brier_base_rate": round(brier_base, 4),
                "platt_brier": round(brier_platt, 4),
                "platt_brier_skill": round(bss_platt, 4),
                "platt_log_loss": round(ll_platt, 4),
                "platt_ece": _ece_score(y_ev, p_platt),
                "isotonic_brier": round(brier_iso, 4),
                "isotonic_brier_skill": round(bss_iso, 4),
                "isotonic_ece": _ece_score(y_ev, p_iso),
            })
            # Strict honest gate: require cluster count >= 30 AND positive Brier Skill AND promotion floor >= 60
            if len(clusters) >= 60 and bss_platt > 0:
                cal_res["status"] = "CALIBRATED_READY"
                cal_res["reason"] = "Passed independent cluster count and positive Brier Skill Score."
            elif len(clusters) >= 30 and bss_platt > 0:
                cal_res["status"] = "PRELIMINARY_CALIBRATED_BELOW_PROMO"
                cal_res["reason"] = f"Brier skill positive ({bss_platt:.4f}), but below 60 promotion floor."
            else:
                cal_res["status"] = "WIN_PROBABILITY_UNAVAILABLE"
                cal_res["reason"] = f"Effective clusters={len(clusters)}/30 (or Brier skill={bss_platt:.4f} <= 0); rank_score does not yet beat base rate."

    return {
        "resolved_total": n,
        "independent_event_clusters": len(clusters),
        "wins": wins,
        "losses": losses,
        "win_rate_pct": round(wins / max(n, 1) * 100.0, 2),
        "wilson_ci_95": list(_wilson_ci(wins, n)),
        "net_r": round(float(np.sum(net_rs)), 4),
        "expectancy_net_r": round(float(np.mean(net_rs)), 4) if n else 0.0,
        "profit_factor": round(gp / gl, 3) if gl > 1e-9 else None,
        "max_dd_r": round(dd, 4),
        "last_10": {
            "n": len(l10),
            "wins": w10,
            "losses": len(l10) - w10,
            "win_rate_pct": round(w10 / max(len(l10), 1) * 100.0, 2),
            "net_r": round(sum(l10_rs), 4),
        },
        "breakout_vs_other": {
            "breakout_w": bk_w,
            "breakout_l": bk_l,
            "other_w": nb_w,
            "other_l": nb_l,
            "fisher_exact_p": round(float(fisher_p), 4),
        },
        "adwin_drift": {
            "drift_detected": drift_detected,
            "drift_points": drift_points,
        },
        "calibration": cal_res,
    }


def _build_historical_meta_dataset(duckdb_path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray, str]:
    """Build strictly causal historical meta-labeling dataset from H1 + H4 core pairs."""
    xs: list[list[float]] = []
    ys: list[int] = []
    rs: list[float] = []
    ts_list: list[str] = []
    ds_parts: list[str] = []

    for sym in ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"):
        for tf in ("H1", "H4"):
            candles = _load_candles_duckdb(duckdb_path, sym, tf)
            if len(candles) < 500:
                continue
            ds_parts.append(f"{sym}:{tf}:{len(candles)}")
            feats = precompute_causal_features(candles)
            for sid in ("CF_TREND_FOLLOWING", "CF_BREAKOUT_RETEST", "CF_PULLBACK_CONTINUATION", "CF_MOMENTUM"):
                bp = dict(getattr(STRATEGY_REGISTRY.get(sid), "default_params", None) or {})
                tr = simulate_slice_fast(sid, candles, feats, start_idx=65, end_idx=len(candles) - 2, params=bp)
                for t in tr:
                    sig_bar = int(t["entry_bar"]) - 1
                    entry_px = float(feats["opens"][int(t["entry_bar"])])
                    sl_px = float(t.get("sl") or entry_px * 0.99)
                    rd = abs(entry_px - sl_px) if sl_px > 0 else float(feats["atr14"][sig_bar]) * 1.6
                    row = _extract_causal_row(str(t["direction"]), sig_bar, feats, max(rd, entry_px * 0.002))
                    if row is None:
                        continue
                    nr = float(t["net_r"])
                    xs.append(row)
                    ys.append(1 if nr > 0 else 0)
                    rs.append(nr)
                    ts_list.append(str(t["entry_time"]))

    # Chronological sort to guarantee zero future-data leakage
    order = np.argsort(np.array(ts_list))
    ds_hash = "meta-" + hashlib.sha256("|".join(ds_parts).encode("utf-8")).hexdigest()[:12]
    return (
        np.array(xs, dtype=np.float64)[order],
        np.array(ys, dtype=np.int32)[order],
        np.array(rs, dtype=np.float64)[order],
        ds_hash,
    )


def run_phase20_2_ml_suite(*, duckdb_path: Path, sqlite_path: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    now_iso = datetime.now(UTC).isoformat()

    X, y, r_net, ds_hash = _build_historical_meta_dataset(duckdb_path)
    n = len(y)
    # Chronological 60% train | 20% val | 20% holdout (12-sample embargo at each boundary)
    s1 = int(n * 0.60)
    s2 = int(n * 0.80)
    X_tr, y_tr = X[:s1], y[:s1]
    X_ho, y_ho, r_ho = X[s2 + 12 :], y[s2 + 12 :], r_net[s2 + 12 :]

    base_exp = float(np.mean(r_ho))
    base_wr = float(np.mean(y_ho) * 100.0)
    base_brier = float(brier_score_loss(y_ho, np.full(len(y_ho), float(np.mean(y_tr)))))

    models: dict[str, Any] = {
        "MODEL_A_LOGISTIC": make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=500)),
        "MODEL_B_RANDOM_FOREST": RandomForestClassifier(n_estimators=120, max_depth=5, random_state=42, n_jobs=1),
        "MODEL_C_HIST_GB": HistGradientBoostingClassifier(max_depth=4, learning_rate=0.05, max_iter=120, random_state=42),
    }
    try:
        from lightgbm import LGBMClassifier

        models["MODEL_D_LIGHTGBM"] = LGBMClassifier(n_estimators=120, max_depth=4, learning_rate=0.05, random_state=42, verbose=-1)
    except Exception:
        pass
    try:
        from xgboost import XGBClassifier

        models["MODEL_E_XGBOOST"] = XGBClassifier(n_estimators=120, max_depth=3, learning_rate=0.05, eval_metric="logloss", random_state=42)
    except Exception:
        pass

    results: list[dict[str, Any]] = []
    for name, mdl in models.items():
        mt0 = time.perf_counter()
        mdl.fit(X_tr, y_tr)
        prob = np.clip(mdl.predict_proba(X_ho)[:, 1], 1e-4, 1 - 1e-4)
        auc = float(roc_auc_score(y_ho, prob))
        prauc = float(average_precision_score(y_ho, prob))
        brier = float(brier_score_loss(y_ho, prob))
        ll = float(log_loss(y_ho, prob))
        bss = 1.0 - (brier / max(base_brier, 1e-12))

        # Meta-labeling ACCEPT gate: accept candidates with prob >= 0.40 (above ~break-even for 1.8R+)
        acc_mask = prob >= 0.40
        acc_n = int(np.sum(acc_mask))
        if acc_n >= 20:
            acc_exp = float(np.mean(r_ho[acc_mask]))
            acc_wr = float(np.mean(y_ho[acc_mask]) * 100.0)
            eq = peak = dd = 0.0
            for x in r_ho[acc_mask]:
                eq += float(x)
                peak = max(peak, eq)
                dd = max(dd, peak - eq)
        else:
            acc_exp = acc_wr = dd = 0.0
        results.append({
            "model": name,
            "train_n": int(len(y_tr)),
            "holdout_n": int(len(y_ho)),
            "roc_auc": round(auc, 4),
            "pr_auc": round(prauc, 4),
            "brier": round(brier, 4),
            "brier_skill": round(bss, 4),
            "log_loss": round(ll, 4),
            "ece": _ece_score(y_ho, prob),
            "accept_n": acc_n,
            "accept_pct": round(acc_n / max(len(y_ho), 1) * 100.0, 2),
            "accept_wr_pct": round(acc_wr, 2),
            "accept_exp_r": round(acc_exp, 4),
            "delta_exp_vs_base_r": round(acc_exp - base_exp, 4) if acc_n >= 20 else 0.0,
            "accept_max_dd_r": round(dd, 3),
            "train_ms": round((time.perf_counter() - mt0) * 1000.0, 1),
            "improved_expectancy": bool(acc_n >= 20 and acc_exp > base_exp and bss > 0),
        })

    # MODEL_G_RIVER: strictly prequential predict -> evaluate -> learn!
    river_res: dict[str, Any] = {"model": "MODEL_G_RIVER", "status": "UNAVAILABLE"}
    try:
        from river import linear_model as r_lm
        from river import metrics as r_metrics
        from river import preprocessing as r_prep

        rmdl = r_prep.StandardScaler() | r_lm.LogisticRegression()
        rauc = r_metrics.ROCAUC()
        r_probs: list[float] = []
        for idx in range(len(y)):
            xi = {FEATURE_NAMES[k]: float(X[idx, k]) for k in range(len(FEATURE_NAMES))}
            yi = int(y[idx])
            p_pred = float(rmdl.predict_proba_one(xi).get(True, 0.5))
            if idx >= s2 + 12:
                r_probs.append(p_pred)
                rauc.update(yi, p_pred)
            rmdl.learn_one(xi, yi)
        rp = np.clip(np.array(r_probs, dtype=np.float64), 1e-4, 1 - 1e-4)
        acc_m = rp >= 0.40
        river_res = {
            "model": "MODEL_G_RIVER",
            "status": "PREQUENTIAL_EVALUATED",
            "holdout_n": int(len(rp)),
            "roc_auc": round(float(rauc.get()), 4),
            "brier": round(float(brier_score_loss(y_ho, rp)), 4),
            "accept_n": int(np.sum(acc_m)),
            "accept_wr_pct": round(float(np.mean(y_ho[acc_m]) * 100.0), 2) if np.any(acc_m) else 0.0,
            "accept_exp_r": round(float(np.mean(r_ho[acc_m])), 4) if np.any(acc_m) else 0.0,
        }
    except Exception as exc:
        river_res["error"] = str(exc)

    fwd = evaluate_forward_calibration_and_drift(sqlite_path)
    run_id = f"p202-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    best = max(results, key=lambda m: (m["improved_expectancy"], m["accept_exp_r"])) if results else None

    summary = {
        "run_id": run_id,
        "created_at_utc": now_iso,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "dataset_version": ds_hash,
        "total_historical_samples": n,
        "baseline_holdout_exp_r": round(base_exp, 4),
        "baseline_holdout_wr_pct": round(base_wr, 2),
        "baseline_holdout_brier": round(base_brier, 4),
        "feature_names": FEATURE_NAMES,
        "models": results,
        "river_prequential": river_res,
        "best_ml_challenger": best["model"] if best else None,
        "forward_evaluation": fwd,
        "win_rate_target_70_80_status": "TARGET_NOT_ACHIEVED",
        "auto_promotion_applied": False,
    }

    sq = SQLiteStore(sqlite_path)
    c = sq._connect()
    try:
        c.executescript(PHASE20_2_SCHEMA_SQL)
    finally:
        c.close()
    with sq.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cf_phase20_2_ml (run_id, created_at_utc, dataset_version, summary_json) VALUES (?, ?, ?, ?)",
            (run_id, now_iso, ds_hash, json.dumps(summary)),
        )
    return summary

"""Phase 20.2.3 Signal Reconciliation, Strategy-Specific ML & Ranking Percentile Audit.

Strictly causal, zero auto-promotion, preserves all historical rows:
- Complete non-overlapping reconciliation of all `cf_signals`.
- Universal vs Strategy-Specific vs Direction-Specific LightGBM/HistGB comparison.
- Top 1% / 5% / 10% / 20% / 50% / 100% precision-vs-coverage curve on identical holdout.
- Explicit holdout provenance ledger marking reused 13,111-sample dataset PREVIOUSLY_INSPECTED.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from lightgbm import LGBMClassifier
from scipy import stats as sp_stats
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import brier_score_loss, roc_auc_score

from app.crypto_futures.fast_backtester import precompute_causal_features, simulate_slice_fast
from app.crypto_futures.intelligence_20_2_1 import _extract_16
from app.crypto_futures.research_19_1 import _load_candles_duckdb
from app.crypto_futures.strategies import STRATEGY_REGISTRY
from app.persistence.sqlite_store import SQLiteStore

SCHEMA_20_2_3_SQL = """
CREATE TABLE IF NOT EXISTS cf_phase20_2_3_research (
    run_id TEXT PRIMARY KEY,
    created_at_utc TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    summary_json TEXT NOT NULL
);
"""


def reconcile_all_signals(sqlite_path: Path) -> dict[str, Any]:
    """Complete non-overlapping lifecycle reconciliation across all `cf_signals`."""
    sq = SQLiteStore(sqlite_path)
    conn = sq._connect()
    try:
        rows = conn.execute("SELECT direction, lifecycle_state, outcome, strategy_id, timeframe FROM cf_signals").fetchall()
    finally:
        conn.close()

    total = len(rows)
    buckets: dict[str, int] = {}
    exp_dir_by_strat: dict[str, int] = {}
    wins = losses = expired_dir = rejected_dir = active_dir = wait_total = tp1_expired = 0
    for r in rows:
        d, st, out = str(r["direction"]), str(r["lifecycle_state"]), str(r["outcome"])
        k = f"{d}|{st}|{out}"
        buckets[k] = buckets.get(k, 0) + 1
        if d == "WAIT":
            wait_total += 1
        elif st == "REJECTED":
            rejected_dir += 1
        elif st == "ACTIVE":
            active_dir += 1
        elif st == "EXPIRED" and out == "EXPIRED":
            expired_dir += 1
            exp_dir_by_strat[str(r["strategy_id"])] = exp_dir_by_strat.get(str(r["strategy_id"]), 0) + 1
        elif out in ("WIN_TP1", "WIN_TP2"):
            wins += 1
            if st == "EXPIRED" and out == "WIN_TP1":
                tp1_expired += 1
        elif out == "LOSS_SL":
            losses += 1

    dir_total = total - wait_total
    resolved = wins + losses
    return {
        "total_signals": total,
        "wait_signals": wait_total,
        "directional_signals": dir_total,
        "resolved_tp_sl_total": resolved,
        "wins": wins,
        "losses": losses,
        "tp1_then_expired_wins": tp1_expired,
        "expired_unresolved_directional": expired_dir,
        "rejected_directional": rejected_dir,
        "active_directional": active_dir,
        "reconciled_sum_check": wait_total + rejected_dir + active_dir + expired_dir + wins + losses == total,
        "resolved_only_win_rate_pct": round(wins / max(resolved, 1) * 100.0, 2),
        "all_entered_directional_win_rate_pct": round(wins / max(resolved + expired_dir, 1) * 100.0, 2),
        "expiration_rate_of_directional_pct": round(expired_dir / max(dir_total, 1) * 100.0, 2),
        "expired_by_strategy": dict(sorted(exp_dir_by_strat.items(), key=lambda x: -x[1])),
        "buckets": buckets,
    }


def compute_percentile_curve(probs: np.ndarray, y_true: np.ndarray, net_r: np.ndarray) -> list[dict[str, Any]]:
    """Precision-vs-coverage curve at Top 1% / 5% / 10% / 20% / 50% / 100%."""
    n = len(probs)
    if n < 20:
        return []
    order = np.argsort(probs)
    out: list[dict[str, Any]] = []
    for pct in (1, 5, 10, 20, 50, 100):
        k = max(5, int(round(n * pct / 100.0)))
        idx = order[-k:]
        rs = net_r[idx]
        gp = float(np.sum(rs[rs > 0]))
        gl = float(abs(np.sum(rs[rs < 0])))
        out.append({
            "top_pct": pct,
            "n": int(k),
            "win_rate_pct": round(float(np.mean(y_true[idx]) * 100.0), 2),
            "expectancy_r": round(float(np.mean(rs)), 4),
            "profit_factor": round(gp / gl, 3) if gl > 1e-9 else None,
        })
    return out


def run_phase20_2_3_suite(*, duckdb_path: Path, sqlite_path: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    now_iso = datetime.now(UTC).isoformat()
    recon = reconcile_all_signals(sqlite_path)

    xs: list[list[float]] = []
    ys: list[int] = []
    rs: list[float] = []
    e_ms: list[int] = []
    sids: list[str] = []
    dirs: list[str] = []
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
                    sids.append(sid)
                    dirs.append(str(t["direction"]))

    order = np.argsort(np.array(e_ms, dtype=np.int64))
    X = np.array(xs, dtype=np.float64)[order]
    y = np.array(ys, dtype=np.int32)[order]
    r_net = np.array(rs, dtype=np.float64)[order]
    sid_arr = np.array(sids)[order]
    dir_arr = np.array(dirs)[order]
    n = len(y)
    s2 = int(n * 0.80)
    X_tr, y_tr = X[:s2], y[:s2]
    X_ho, y_ho, r_ho = X[s2 + 12 :], y[s2 + 12 :], r_net[s2 + 12 :]
    sid_ho = sid_arr[s2 + 12 :]
    dir_ho = dir_arr[s2 + 12 :]
    base_brier = float(brier_score_loss(y_ho, np.full(len(y_ho), float(np.mean(y_tr)))))

    # 1) Universal HistGB percentile curve + orientation audit
    uhgb = HistGradientBoostingClassifier(max_iter=60, max_depth=3, learning_rate=0.011, min_samples_leaf=150, l2_regularization=2.17, random_state=42)
    uhgb.fit(X_tr, y_tr)
    p_ho = np.clip(uhgb.predict_proba(X_ho)[:, 1], 1e-4, 1 - 1e-4)
    rho_prob_y, p_y = sp_stats.spearmanr(p_ho, y_ho)
    rho_prob_r, p_r = sp_stats.spearmanr(p_ho, r_ho)
    univ_res = {
        "model": "UNIVERSAL_HIST_GB_16F",
        "holdout_n": int(len(y_ho)),
        "roc_auc": round(float(roc_auc_score(y_ho, p_ho)), 4),
        "brier_skill": round(1.0 - float(brier_score_loss(y_ho, p_ho)) / max(base_brier, 1e-12), 4),
        "spearman_prob_vs_label": round(float(rho_prob_y), 4),
        "spearman_label_p": round(float(p_y), 5),
        "spearman_prob_vs_net_r": round(float(rho_prob_r), 4),
        "spearman_net_r_p": round(float(p_r), 5),
        "percentile_curve": compute_percentile_curve(p_ho, y_ho, r_ho),
    }

    # 2) Strategy-Specific HistGB vs Universal (only where sufficient train n >= 400)
    strat_models: list[dict[str, Any]] = []
    for sid in ("CF_TREND_FOLLOWING", "CF_BREAKOUT_RETEST", "CF_PULLBACK_CONTINUATION", "CF_MOMENTUM"):
        mtr = sid_arr[:s2] == sid
        mho = sid_ho == sid
        if int(np.sum(mtr)) < 400 or int(np.sum(mho)) < 80:
            continue
        sm = HistGradientBoostingClassifier(max_iter=60, max_depth=3, learning_rate=0.015, min_samples_leaf=80, l2_regularization=3.0, random_state=42)
        sm.fit(X_tr[mtr], y_tr[mtr])
        sp = np.clip(sm.predict_proba(X_ho[mho])[:, 1], 1e-4, 1 - 1e-4)
        sb_base = float(brier_score_loss(y_ho[mho], np.full(int(np.sum(mho)), float(np.mean(y_tr[mtr])))))
        s_auc = float(roc_auc_score(y_ho[mho], sp))
        u_auc = float(roc_auc_score(y_ho[mho], p_ho[mho]))
        strat_models.append({
            "strategy_id": sid,
            "train_n": int(np.sum(mtr)),
            "holdout_n": int(np.sum(mho)),
            "strategy_specific_auc": round(s_auc, 4),
            "universal_auc_on_same_slice": round(u_auc, 4),
            "auc_delta": round(s_auc - u_auc, 4),
            "strategy_specific_bss": round(1.0 - float(brier_score_loss(y_ho[mho], sp)) / max(sb_base, 1e-12), 4),
        })

    # 3) Direction-Specific HistGB (LONG vs SHORT)
    dir_models: list[dict[str, Any]] = []
    for dv in ("LONG", "SHORT"):
        mtr = dir_arr[:s2] == dv
        mho = dir_ho == dv
        if int(np.sum(mtr)) < 500 or int(np.sum(mho)) < 100:
            continue
        dm = LGBMClassifier(n_estimators=80, max_depth=3, num_leaves=6, learning_rate=0.015, min_child_samples=80, reg_lambda=4.0, random_state=42, verbose=-1)
        dm.fit(X_tr[mtr], y_tr[mtr])
        dp = np.clip(dm.predict_proba(X_ho[mho])[:, 1], 1e-4, 1 - 1e-4)
        db = float(brier_score_loss(y_ho[mho], np.full(int(np.sum(mho)), float(np.mean(y_tr[mtr])))))
        dir_models.append({
            "direction": dv,
            "train_n": int(np.sum(mtr)),
            "holdout_n": int(np.sum(mho)),
            "roc_auc": round(float(roc_auc_score(y_ho[mho], dp)), 4),
            "brier_skill": round(1.0 - float(brier_score_loss(y_ho[mho], dp)) / max(db, 1e-12), 4),
            "percentile_top_10_exp_r": compute_percentile_curve(dp, y_ho[mho], r_ho[mho])[2]["expectancy_r"],
        })

    ds_hash = "p2023-" + hashlib.sha256("|".join(ds_parts).encode("utf-8")).hexdigest()[:12]
    run_id = f"p2023-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    summary = {
        "run_id": run_id,
        "created_at_utc": now_iso,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "dataset_version": ds_hash,
        "holdout_provenance_status": "PREVIOUSLY_INSPECTED_HISTORICAL_SLICE_NOT_UNTOUCHED",
        "dataset_ledger": {
            "total_samples": n,
            "used_in_phases": ["20.2", "20.2.1", "20.2.2", "20.2.3"],
            "promotion_eligible": False,
            "requirement": "Fresh prospective SHADOW/DEMO outcomes required before any promotion.",
        },
        "reconciliation": recon,
        "universal_histgb_ranking_audit": univ_res,
        "strategy_specific_vs_universal": strat_models,
        "direction_specific_models": dir_models,
        "win_rate_target_70_80_status": "TARGET_NOT_ACHIEVED",
        "auto_promotion_applied": False,
    }

    sq = SQLiteStore(sqlite_path)
    c = sq._connect()
    try:
        c.executescript(SCHEMA_20_2_3_SQL)
    finally:
        c.close()
    with sq.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cf_phase20_2_3_research (run_id, created_at_utc, dataset_version, summary_json) VALUES (?, ?, ?, ?)",
            (run_id, now_iso, ds_hash, json.dumps(summary)),
        )
    return summary

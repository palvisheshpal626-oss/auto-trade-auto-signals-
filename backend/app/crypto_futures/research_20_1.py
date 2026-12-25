"""Phase 20.1 Advanced Quantitative Strategy Research & Forensic Cohort Analysis.

Strictly causal, zero look-ahead, zero duplication. Reuses fast_backtester.py and
research_19_1.py on the expanded 430k+ DuckDB archive:
- 3-fold expanding walk-forward with 12-bar embargo + 1.0x / 1.5x / 2.0x cost stress.
- Separate LONG & SHORT champion discovery.
- Cost-drag comparison across M15 vs H1 vs H4 vs D1.
- Forensic winning vs losing cohort analysis on genuine forward SHADOW outcomes
  (including Fisher exact / bootstrap CI / correlated-cluster effective sample size).
- Persists summary to SQLite `cf_phase20_1_research`.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
from scipy import stats as sp_stats

from app.crypto_futures.backtester import _metrics_from_trades
from app.crypto_futures.fast_backtester import precompute_causal_features, simulate_slice_fast
from app.crypto_futures.research_19_1 import (
    CORE_SYMBOLS,
    PRICE_BASED_STRATEGIES,
    _block_bootstrap_mc,
    _direction_metrics,
    _load_candles_duckdb,
    _wilson_ci,
)
from app.crypto_futures.strategies import STRATEGY_REGISTRY
from app.persistence.sqlite_store import SQLiteStore

PHASE20_1_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_phase20_1_research (
    run_id TEXT PRIMARY KEY,
    created_at_utc TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    summary_json TEXT NOT NULL
);
"""


def _embargo_3fold_wf(
    sid: str,
    candles: list[Any],
    feats: dict[str, np.ndarray],
    params: dict[str, Any],
    flt: Any,
    *,
    fee_bps_rt: float = 10.0,
    slippage_bps_rt: float = 4.0,
    funding_bps_8h: float = 1.0,
    embargo_bars: int = 12,
) -> list[dict[str, Any]]:
    """3-fold expanding chronological walk-forward across full series with `embargo_bars`."""
    n = len(candles)
    folds = [
        (int(n * 0.40), int(n * 0.60)),
        (int(n * 0.60), int(n * 0.80)),
        (int(n * 0.80), n - 1),
    ]
    out: list[dict[str, Any]] = []
    for a, b in folds:
        if b - a <= embargo_bars + 10:
            continue
        out.extend(
            simulate_slice_fast(
                sid,
                candles,
                feats,
                start_idx=a + embargo_bars,
                end_idx=b,
                params=params,
                fee_bps_rt=fee_bps_rt,
                slippage_bps_rt=slippage_bps_rt,
                funding_bps_8h=funding_bps_8h,
                entry_filter_fn=flt,
            )
        )
    return out


def _filter_factory(name: str):
    def _regime_rvol(d: str, i: int, f: dict[str, np.ndarray]) -> bool:
        if i < 5:
            return False
        adx, e21, e50, e21p, vm = f["adx14"][i], f["ema21"][i], f["ema50"][i], f["ema21"][i - 5], f["vol_ma20_prev"][i]
        if not all(np.isfinite(x) for x in (adx, e21, e50, e21p, vm)) or vm <= 0:
            return False
        aligned = (e21 > e50 and e21 > e21p) if d == "LONG" else (e21 < e50 and e21 < e21p)
        return bool(aligned and adx >= 22.0 and f["vols"][i] >= vm * 1.15)

    def _rvol_1_2(_d: str, i: int, f: dict[str, np.ndarray]) -> bool:
        vm = f["vol_ma20_prev"][i]
        return bool(np.isfinite(vm) and vm > 0 and f["vols"][i] >= vm * 1.20)

    return {
        "BASE": None,
        "RVOL_1_2": _rvol_1_2,
        "REGIME_RVOL": _regime_rvol,
    }[name]


def analyze_forward_cohorts(sqlite_path: Path) -> dict[str, Any]:
    """Statistical forensic comparison of winning vs losing forward SHADOW signals."""
    sq = SQLiteStore(sqlite_path)
    conn = sq._connect()
    try:
        rows = conn.execute(
            """
            SELECT signal_id, instrument, timeframe, direction, strategy_id, outcome,
                   realized_r, realized_net_r, rank_score, closed_at_utc, payload_json
            FROM cf_signals
            WHERE outcome IN ('WIN_TP1', 'WIN_TP2', 'LOSS_SL', 'BREAKEVEN')
            ORDER BY closed_at_utc DESC
            """
        ).fetchall()
    finally:
        conn.close()

    items = [dict(r) for r in rows]
    wins = [r for r in items if r["outcome"] in ("WIN_TP1", "WIN_TP2")]
    losses = [r for r in items if r["outcome"] == "LOSS_SL"]
    rs = [float(r["realized_net_r"] or 0.0) for r in items]

    # Correlated cluster count: unique (instrument, closed_at_utc[:16])
    clusters = {(r["instrument"], str(r["closed_at_utc"] or "")[:16]) for r in items}
    # Cost drag measurement on losses (net_r vs -1.0 gross SL)
    loss_cost_drags = [round(abs(float(r["realized_net_r"] or -1.0)) - 1.0, 4) for r in losses if float(r["realized_net_r"] or 0.0) < -1.0]

    # Fisher exact test: BREAKOUT vs non-BREAKOUT
    bk_w = bk_l = nb_w = nb_l = 0
    w_ranks: list[float] = []
    l_ranks: list[float] = []
    by_strat: dict[str, dict[str, Any]] = {}
    for r in items:
        p = json.loads(r["payload_json"] or "{}")
        reg = str(p.get("market_regime") or "UNKNOWN")
        is_w = r["outcome"] in ("WIN_TP1", "WIN_TP2")
        rk = float(r["rank_score"] or 0.0)
        if is_w:
            w_ranks.append(rk)
            if reg == "BREAKOUT":
                bk_w += 1
            else:
                nb_w += 1
        elif r["outcome"] == "LOSS_SL":
            l_ranks.append(rk)
            if reg == "BREAKOUT":
                bk_l += 1
            else:
                nb_l += 1
        s = by_strat.setdefault(r["strategy_id"], {"wins": 0, "losses": 0, "net_r": 0.0})
        if is_w:
            s["wins"] += 1
        elif r["outcome"] == "LOSS_SL":
            s["losses"] += 1
        s["net_r"] = round(s["net_r"] + float(r["realized_net_r"] or 0.0), 4)

    _, fisher_p = sp_stats.fisher_exact([[bk_w, bk_l], [nb_w, nb_l]])
    rank_mw_p = None
    if len(w_ranks) >= 3 and len(l_ranks) >= 3:
        _, rank_mw_p = sp_stats.mannwhitneyu(w_ranks, l_ranks, alternative="two-sided")

    # Last 10
    l10 = items[:10]
    w10 = sum(1 for r in l10 if r["outcome"] in ("WIN_TP1", "WIN_TP2"))
    l10_rs = [float(r["realized_net_r"] or 0.0) for r in l10]

    # Bootstrap 95% CI on mean expectancy
    boot_ci = None
    if len(rs) >= 8:
        rng = np.random.default_rng(42)
        arr = np.array(rs, dtype=np.float64)
        means = [float(np.mean(rng.choice(arr, size=len(arr), replace=True))) for _ in range(1000)]
        boot_ci = [round(float(np.percentile(means, 2.5)), 4), round(float(np.percentile(means, 97.5)), 4)]

    gp = sum(x for x in rs if x > 0)
    gl = abs(sum(x for x in rs if x < 0))
    eq = peak = dd = 0.0
    for x in reversed(rs):
        eq += x
        peak = max(peak, eq)
        dd = max(dd, peak - eq)

    return {
        "resolved_total": len(items),
        "unique_symbol_timestamp_clusters": len(clusters),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / max(len(wins) + len(losses), 1) * 100.0, 2),
        "wilson_ci_95": list(_wilson_ci(len(wins), len(wins) + len(losses))),
        "net_r": round(sum(rs), 4),
        "expectancy_net_r": round(sum(rs) / max(len(items), 1), 4),
        "expectancy_bootstrap_95_ci": boot_ci,
        "profit_factor": round(gp / gl, 3) if gl > 1e-9 else None,
        "max_dd_r": round(dd, 4),
        "last_10": {
            "n": len(l10),
            "wins": w10,
            "losses": len(l10) - w10,
            "win_rate_pct": round(w10 / max(len(l10), 1) * 100.0, 2),
            "net_r": round(sum(l10_rs), 4),
            "expectancy_net_r": round(sum(l10_rs) / max(len(l10), 1), 4),
        },
        "avg_win_rank_score": round(float(np.mean(w_ranks)), 2) if w_ranks else None,
        "avg_loss_rank_score": round(float(np.mean(l_ranks)), 2) if l_ranks else None,
        "rank_mann_whitney_p": round(float(rank_mw_p), 4) if rank_mw_p is not None else None,
        "breakout_vs_other_table": {"breakout_w": bk_w, "breakout_l": bk_l, "other_w": nb_w, "other_l": nb_l, "fisher_exact_p": round(float(fisher_p), 4)},
        "avg_loss_cost_drag_r": round(float(np.mean(loss_cost_drags)), 4) if loss_cost_drags else 0.0,
        "max_loss_cost_drag_r": round(float(max(loss_cost_drags)), 4) if loss_cost_drags else 0.0,
        "by_strategy": by_strat,
        "note": "Small forward sample (n<30); statistical tests are exploratory hypotheses only.",
    }


def run_phase20_1_research(*, duckdb_path: Path, sqlite_path: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    now_iso = datetime.now(UTC).isoformat()

    dcon = duckdb.connect(str(duckdb_path), read_only=True)
    ddb_counts = {
        t: int(dcon.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
        for t in ("cf_candles", "cf_funding_history", "cf_oi_history", "cf_liquidations")
    }
    dcon.close()

    rows: list[dict[str, Any]] = []
    ds_parts: list[str] = []
    tf_cost_summary: dict[str, list[float]] = {}

    for sym in CORE_SYMBOLS:
        for tf in ("M15", "H1", "H4", "D1"):
            candles = _load_candles_duckdb(duckdb_path, sym, tf)
            if len(candles) < 300:
                continue
            ds_parts.append(f"{sym}:{tf}:{len(candles)}:{candles[-1].open_time_ms}")
            feats = precompute_causal_features(candles)
            for sid in PRICE_BASED_STRATEGIES:
                bp = dict(getattr(STRATEGY_REGISTRY.get(sid), "default_params", None) or {})
                for fname in ("BASE", "RVOL_1_2", "REGIME_RVOL"):
                    flt = _filter_factory(fname)
                    tr10 = _embargo_3fold_wf(sid, candles, feats, bp, flt, fee_bps_rt=10.0, slippage_bps_rt=4.0, funding_bps_8h=1.0, embargo_bars=12)
                    if len(tr10) < 20:
                        continue
                    tr15 = _embargo_3fold_wf(sid, candles, feats, bp, flt, fee_bps_rt=15.0, slippage_bps_rt=6.0, funding_bps_8h=1.5, embargo_bars=12)
                    tr20 = _embargo_3fold_wf(sid, candles, feats, bp, flt, fee_bps_rt=20.0, slippage_bps_rt=8.0, funding_bps_8h=2.0, embargo_bars=12)
                    m10 = _metrics_from_trades(tr10)
                    m15 = _metrics_from_trades(tr15) if tr15 else {"expectancy_r": 0.0}
                    m20 = _metrics_from_trades(tr20) if tr20 else {"expectancy_r": 0.0}
                    lm = _direction_metrics(tr10, "LONG")
                    sm = _direction_metrics(tr10, "SHORT")
                    # Cost drag estimate: mean(base - stress20)
                    drag_est = float(m10["expectancy_r"]) - float(m20["expectancy_r"])
                    tf_cost_summary.setdefault(tf, []).append(drag_est)

                    e10, e15, e20 = float(m10["expectancy_r"]), float(m15["expectancy_r"]), float(m20["expectancy_r"])
                    if e10 > 0 and e15 > 0 and e20 > 0:
                        status = "ROBUST_2X_COST"
                    elif e10 > 0 and e15 > 0:
                        status = "VALIDATED_1_5X_COST"
                    elif e10 > 0:
                        status = "FRAGILE_COST"
                    else:
                        status = "REJECTED_NEGATIVE"

                    item = {
                        "strategy_id": sid,
                        "filter": fname,
                        "symbol": sym,
                        "timeframe": tf,
                        "bars": len(candles),
                        "wf_trades": len(tr10),
                        "wr_pct": round(float(m10["win_rate_pct"]), 2),
                        "exp_1x_r": round(e10, 4),
                        "exp_15x_r": round(e15, 4),
                        "exp_20x_r": round(e20, 4),
                        "pf": round(float(m10["profit_factor"]), 3) if m10.get("profit_factor") is not None else None,
                        "max_dd_r": round(float(m10["max_dd_r"]), 3),
                        "long_exp_r": lm["expectancy_r"],
                        "long_trades": lm["trades"],
                        "short_exp_r": sm["expectancy_r"],
                        "short_trades": sm["trades"],
                        "status": status,
                    }
                    if status == "ROBUST_2X_COST":
                        item["monte_carlo"] = _block_bootstrap_mc([float(t["net_r"]) for t in tr10], n_sims=300, block_size=3)
                    rows.append(item)

    status_counts: dict[str, int] = {}
    for r in rows:
        status_counts[r["status"]] = status_counts.get(r["status"], 0) + 1

    robust_2x = sorted([r for r in rows if r["status"] == "ROBUST_2X_COST"], key=lambda x: x["exp_20x_r"], reverse=True)
    strongest_long = sorted([r for r in rows if (r["long_trades"] or 0) >= 20 and (r["long_exp_r"] or 0) > 0], key=lambda x: x["long_exp_r"], reverse=True)[:5]
    strongest_short = sorted([r for r in rows if (r["short_trades"] or 0) >= 20 and (r["short_exp_r"] or 0) > 0], key=lambda x: x["short_exp_r"], reverse=True)[:5]

    tf_avg_drag = {tf: round(float(np.mean(vs)), 4) for tf, vs in tf_cost_summary.items() if vs}
    cohorts = analyze_forward_cohorts(sqlite_path)
    ds_ver = "duckdb-p201-" + hashlib.sha256("|".join(ds_parts).encode("utf-8")).hexdigest()[:12]
    run_id = f"p201-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    hit_70 = [r for r in robust_2x if r["wr_pct"] >= 70.0]

    summary = {
        "run_id": run_id,
        "created_at_utc": now_iso,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "dataset_version": ds_ver,
        "duckdb_counts": ddb_counts,
        "total_configs_tested": len(rows),
        "status_counts": status_counts,
        "robust_2x_count": len(robust_2x),
        "top_robust_2x": robust_2x[:15],
        "strongest_long": strongest_long,
        "strongest_short": strongest_short,
        "tf_avg_cost_drag_delta_r": tf_avg_drag,
        "win_rate_target_70_80_status": "ACHIEVED" if hit_70 else "TARGET_NOT_ACHIEVED",
        "highest_robust_wr_pct": max((r["wr_pct"] for r in robust_2x), default=None),
        "highest_robust_exp_r": max((r["exp_1x_r"] for r in robust_2x), default=None),
        "forward_cohorts": cohorts,
    }

    sq = SQLiteStore(sqlite_path)
    c = sq._connect()
    try:
        c.executescript(PHASE20_1_SCHEMA_SQL)
    finally:
        c.close()
    with sq.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cf_phase20_1_research (run_id, created_at_utc, dataset_version, summary_json) VALUES (?, ?, ?, ?)",
            (run_id, now_iso, ds_ver, json.dumps(summary)),
        )
    return summary

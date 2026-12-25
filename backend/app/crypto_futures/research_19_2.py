"""Phase 19.2 Controlled Self-Learning, High-Selectivity Research & Rolling Forward Windows.

Strictly reuses fast_backtester.py, research_19_1.py, and existing SQLite/DuckDB stores:
- Enforces HOLDOUT_FAILED classification (failed holdouts cannot be PRELIMINARY_OOS/STRONGER_OOS).
- True 3-fold expanding chronological walk-forward + separate untouched 20% final holdout.
- High-selectivity filters (H1_REGIME_ALIGNED, H2_RVOL_1_1, H3_VOL_CAP, H4_COMBINED) on Candidates A-E.
- Controlled Champion/Challenger learning event ledger (`cf_learning_events`).
- Truthful rolling forward SHADOW windows (last 10 / 25 / 50 / 100 — never extrapolates).
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np

from app.crypto_futures.backtester import _metrics_from_trades
from app.crypto_futures.fast_backtester import precompute_causal_features, simulate_slice_fast
from app.crypto_futures.research_19_1 import (
    _block_bootstrap_mc,
    _load_candles_duckdb,
    _readiness_tier,
    _wilson_ci,
)
from app.crypto_futures.strategies import STRATEGY_REGISTRY
from app.persistence.sqlite_store import SQLiteStore

PHASE19_2_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_learning_events (
    event_id TEXT PRIMARY KEY,
    created_at_utc TEXT NOT NULL,
    event_type TEXT NOT NULL,
    champion_strategy TEXT,
    challenger_strategy TEXT,
    dataset_hash TEXT,
    param_hash TEXT,
    reason TEXT NOT NULL,
    supporting_outcomes_count INTEGER NOT NULL DEFAULT 0,
    validation_summary_json TEXT NOT NULL DEFAULT '{}',
    promotion_decision TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cf_phase19_2_research (
    run_id TEXT PRIMARY KEY,
    created_at_utc TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    summary_json TEXT NOT NULL
);
"""


def ingest_funding_rows_idempotent(
    duckdb_con: duckdb.DuckDBPyConnection, symbol: str, raw_rows: list[dict[str, Any]]
) -> tuple[int, int]:
    """Schema-order-independent idempotent insert into `cf_funding_history` using explicit columns."""
    sym = symbol.upper()
    before = int(
        duckdb_con.execute("SELECT COUNT(*) FROM cf_funding_history WHERE symbol = ?", [sym]).fetchone()[0]
    )
    now_dt = datetime.now(UTC).replace(tzinfo=None)
    vals = [
        (
            sym,
            int(x["fundingTime"]),
            float(x["fundingRate"]),
            float(x["markPrice"]) if x.get("markPrice") not in (None, "") else None,
            now_dt,
        )
        for x in raw_rows
        if x.get("fundingTime") is not None and x.get("fundingRate") is not None
    ]
    if vals:
        duckdb_con.executemany(
            """
            INSERT OR IGNORE INTO cf_funding_history (
                symbol, funding_time_ms, funding_rate, mark_price, fetched_at_utc
            ) VALUES (?, ?, ?, ?, ?)
            """,
            vals,
        )
    after = int(
        duckdb_con.execute("SELECT COUNT(*) FROM cf_funding_history WHERE symbol = ?", [sym]).fetchone()[0]
    )
    return before, after


def compute_rolling_windows(resolved_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Truthful rolling forward SHADOW windows (last 10 / 25 / 50 / 100)."""
    # Rows ordered most-recent first
    out: dict[str, Any] = {}
    for w in (10, 25, 50, 100):
        sub = resolved_rows[:w]
        rs = [float(r.get("realized_net_r") or 0.0) for r in sub]
        wins = sum(1 for r in sub if str(r.get("outcome")) in ("WIN_TP1", "WIN_TP2"))
        losses = sum(1 for r in sub if str(r.get("outcome")) == "LOSS_SL")
        be = sum(1 for r in sub if str(r.get("outcome")) == "BREAKEVEN")
        n = wins + losses + be
        gp = sum(x for x in rs if x > 0)
        gl = abs(sum(x for x in rs if x < 0))
        eq = peak = dd = 0.0
        for x in reversed(rs):  # chronological DD
            eq += x
            peak = max(peak, eq)
            dd = max(dd, peak - eq)
        out[f"last_{w}"] = {
            "requested_window": w,
            "actual_sample": n,
            "sufficient_for_window": n >= w,
            "wins": wins,
            "losses": losses,
            "breakeven": be,
            "win_rate_pct": round(wins / (wins + losses) * 100.0, 2) if (wins + losses) > 0 else None,
            "wilson_ci_95": list(_wilson_ci(wins, wins + losses)) if (wins + losses) > 0 else None,
            "net_r": round(sum(rs), 4) if n > 0 else 0.0,
            "expectancy_net_r": round(sum(rs) / n, 4) if n > 0 else None,
            "profit_factor": round(gp / gl, 3) if gl > 1e-9 else None,
            "max_dd_r": round(dd, 4) if n > 0 else 0.0,
        }
    return out


def analyze_loss_patterns(sqlite_path: Path) -> dict[str, Any]:
    """Structured analysis of genuine resolved SHADOW wins & losses."""
    sq = SQLiteStore(sqlite_path)
    conn = sq._connect()
    try:
        rows = conn.execute(
            """
            SELECT signal_id, instrument, timeframe, direction, strategy_id,
                   outcome, realized_net_r, closed_at_utc, payload_json
            FROM cf_signals
            WHERE outcome IN ('WIN_TP1', 'WIN_TP2', 'LOSS_SL', 'BREAKEVEN')
            ORDER BY closed_at_utc DESC
            """
        ).fetchall()
    finally:
        conn.close()

    items = [dict(r) for r in rows]
    patterns: dict[str, int] = {}
    win_regimes: dict[str, int] = {}
    loss_regimes: dict[str, int] = {}
    countertrend_losses = 0
    for r in items:
        p = json.loads(r["payload_json"] or "{}")
        reg = str(p.get("market_regime") or "UNKNOWN")
        d = str(r["direction"] or "")
        out = str(r["outcome"] or "")
        if out in ("WIN_TP1", "WIN_TP2"):
            win_regimes[reg] = win_regimes.get(reg, 0) + 1
        elif out == "LOSS_SL":
            loss_regimes[reg] = loss_regimes.get(reg, 0) + 1
            if d == "SHORT" and reg in ("UPTREND", "STRONG_UPTREND", "BULLISH"):
                patterns["COUNTERTREND_SHORT_IN_UPTREND"] = patterns.get("COUNTERTREND_SHORT_IN_UPTREND", 0) + 1
                countertrend_losses += 1
            elif d == "LONG" and reg in ("DOWNTREND", "STRONG_DOWNTREND", "BEARISH"):
                patterns["COUNTERTREND_LONG_IN_DOWNTREND"] = patterns.get("COUNTERTREND_LONG_IN_DOWNTREND", 0) + 1
                countertrend_losses += 1
            if reg in ("RANGING", "SIDEWAYS"):
                patterns["LOSS_IN_RANGING_REGIME"] = patterns.get("LOSS_IN_RANGING_REGIME", 0) + 1
            if r["strategy_id"] == "CF_MTF_CONFLUENCE":
                patterns["MTF_CONFLUENCE_LOSS"] = patterns.get("MTF_CONFLUENCE_LOSS", 0) + 1
            else:
                patterns[f"LOSS_{r['strategy_id']}"] = patterns.get(f"LOSS_{r['strategy_id']}", 0) + 1

    return {
        "resolved_total": len(items),
        "rolling_windows": compute_rolling_windows(items),
        "win_regimes": win_regimes,
        "loss_regimes": loss_regimes,
        "countertrend_losses": countertrend_losses,
        "recurring_loss_patterns": patterns,
        "note": "Observations from genuine forward SHADOW outcomes; hypotheses require independent validation before any parameter change.",
    }


def _filter_fn(name: str):
    def _h1_regime(d: str, i: int, f: dict[str, np.ndarray]) -> bool:
        if i < 5:
            return False
        adx = f["adx14"][i]
        e21 = f["ema21"][i]
        e50 = f["ema50"][i]
        e21p = f["ema21"][i - 5]
        if not (np.isfinite(adx) and np.isfinite(e21) and np.isfinite(e50) and np.isfinite(e21p)):
            return False
        if d == "LONG":
            return bool(adx >= 22.0 and e21 > e50 and e21 > e21p)
        return bool(adx >= 22.0 and e21 < e50 and e21 < e21p)

    def _h2_rvol(_d: str, i: int, f: dict[str, np.ndarray]) -> bool:
        vm = f["vol_ma20_prev"][i]
        return bool(np.isfinite(vm) and vm > 0 and f["vols"][i] >= vm * 1.10)

    def _h3_vol_cap(_d: str, i: int, f: dict[str, np.ndarray]) -> bool:
        a = f["atr14"][i]
        ab = f["atr_base"][i]
        return bool(np.isfinite(a) and np.isfinite(ab) and ab > 0 and a <= ab * 1.65)

    def _h4_combined(d: str, i: int, f: dict[str, np.ndarray]) -> bool:
        return _h1_regime(d, i, f) and _h2_rvol(d, i, f) and _h3_vol_cap(d, i, f)

    return {
        "BASELINE": None,
        "H1_REGIME_ALIGNED": _h1_regime,
        "H2_RVOL_1_1": _h2_rvol,
        "H3_VOL_CAP": _h3_vol_cap,
        "H4_COMBINED": _h4_combined,
    }[name]


def _three_fold_wf_oos(
    sid: str,
    candles: list[Any],
    feats: dict[str, np.ndarray],
    params: dict[str, Any],
    flt: Any,
    *,
    fee_bps_rt: float = 10.0,
    slippage_bps_rt: float = 4.0,
) -> list[dict[str, Any]]:
    """True 3-fold expanding chronological walk-forward OOS (first 80% only; final 20% untouched)."""
    n80 = int(len(candles) * 0.80)
    folds = [
        (int(n80 * 0.40), int(n80 * 0.60)),
        (int(n80 * 0.60), int(n80 * 0.80)),
        (int(n80 * 0.80), n80),
    ]
    out: list[dict[str, Any]] = []
    for a, b in folds:
        # 6-bar embargo between fold boundaries to avoid overlapping outcome leakage
        out.extend(
            simulate_slice_fast(
                sid,
                candles,
                feats,
                start_idx=a + 6,
                end_idx=max(a + 7, b - 1),
                params=params,
                fee_bps_rt=fee_bps_rt,
                slippage_bps_rt=slippage_bps_rt,
                entry_filter_fn=flt,
            )
        )
    return out


def run_phase19_2_research(
    *, duckdb_path: Path, sqlite_path: Path
) -> dict[str, Any]:
    t0 = time.perf_counter()
    now_iso = datetime.now(UTC).isoformat()

    # 1. Re-classify prior Phase 19.1 210 configs under the strict HOLDOUT_FAILED gate (preserving history!)
    sq = SQLiteStore(sqlite_path)
    init_c = sq._connect()
    try:
        init_c.executescript(PHASE19_2_SCHEMA_SQL)
        prior_row = init_c.execute(
            "SELECT run_id, dataset_version, summary_json FROM cf_phase19_1_research ORDER BY created_at_utc DESC LIMIT 1"
        ).fetchone()
    finally:
        init_c.close()

    reclassified_tiers: dict[str, int] = {}
    holdout_failed_examples: list[dict[str, Any]] = []
    ds_ver = "duckdb-exp-unknown"
    if prior_row:
        p191 = json.loads(prior_row["summary_json"])
        ds_ver = str(prior_row["dataset_version"] or ds_ver)
        for c in p191.get("all_configs") or []:
            new_tier = _readiness_tier(
                int(c.get("oos_trades") or 0),
                float(c.get("oos_expectancy_r") or 0.0),
                float(c.get("stress_15x_exp_r") or 0.0),
                c.get("holdout_expectancy_r"),
            )
            reclassified_tiers[new_tier] = reclassified_tiers.get(new_tier, 0) + 1
            if new_tier == "HOLDOUT_FAILED":
                holdout_failed_examples.append({
                    "strategy_id": c["strategy_id"],
                    "version": c["strategy_version"],
                    "symbol": c["symbol"],
                    "timeframe": c["timeframe"],
                    "oos_trades": c["oos_trades"],
                    "oos_expectancy_r": c["oos_expectancy_r"],
                    "holdout_expectancy_r": c["holdout_expectancy_r"],
                    "old_tier": c["readiness_tier"],
                    "new_tier": new_tier,
                })

    # 2. High-selectivity 3-fold walk-forward + untouched 20% holdout on Candidates A-E
    candidates = [
        ("CANDIDATE_A", "CF_TREND_FOLLOWING", "SOLUSDT", "H1"),
        ("CANDIDATE_B", "CF_PULLBACK_CONTINUATION", "SOLUSDT", "H1"),
        ("CANDIDATE_C", "CF_TREND_FOLLOWING", "SOLUSDT", "H4"),
        ("CANDIDATE_D", "CF_PULLBACK_CONTINUATION", "ETHUSDT", "H4"),
        ("CANDIDATE_E", "CF_TREND_FOLLOWING", "BNBUSDT", "H4"),
    ]
    filter_names = ["BASELINE", "H1_REGIME_ALIGNED", "H2_RVOL_1_1", "H3_VOL_CAP", "H4_COMBINED"]
    high_sel_results: list[dict[str, Any]] = []
    cache: dict[tuple[str, str], tuple[list[Any], dict[str, np.ndarray]]] = {}

    for label, sid, sym, tf in candidates:
        key = (sym, tf)
        if key not in cache:
            cds = _load_candles_duckdb(duckdb_path, sym, tf)
            cache[key] = (cds, precompute_causal_features(cds))
        cds, feats = cache[key]
        if len(cds) < 300:
            continue
        s_hold = int(len(cds) * 0.80)
        bp = dict(getattr(STRATEGY_REGISTRY.get(sid), "default_params", None) or {})
        base_wf = _three_fold_wf_oos(sid, cds, feats, bp, None)
        base_m = _metrics_from_trades(base_wf) if base_wf else {"expectancy_r": 0.0, "max_dd_r": 0.0, "win_rate_pct": 0.0}

        for fn_name in filter_names:
            flt = _filter_fn(fn_name)
            wf = base_wf if fn_name == "BASELINE" else _three_fold_wf_oos(sid, cds, feats, bp, flt)
            wf_s15 = _three_fold_wf_oos(sid, cds, feats, bp, flt, fee_bps_rt=15.0, slippage_bps_rt=6.0)
            hold = simulate_slice_fast(sid, cds, feats, start_idx=s_hold + 6, end_idx=len(cds) - 1, params=bp, entry_filter_fn=flt)
            m = _metrics_from_trades(wf) if wf else {"expectancy_r": 0.0, "max_dd_r": 0.0, "win_rate_pct": 0.0, "profit_factor": None}
            ms = _metrics_from_trades(wf_s15) if wf_s15 else {"expectancy_r": 0.0}
            mh = _metrics_from_trades(hold) if hold else {"expectancy_r": 0.0, "win_rate_pct": 0.0, "max_dd_r": 0.0}
            tier = _readiness_tier(len(wf), float(m["expectancy_r"]), float(ms["expectancy_r"]), float(mh["expectancy_r"]) if hold else None)
            row = {
                "candidate": label,
                "strategy_id": sid,
                "symbol": sym,
                "timeframe": tf,
                "filter": fn_name,
                "wf_trades": len(wf),
                "wf_wr_pct": round(float(m["win_rate_pct"]), 2),
                "wf_exp_r": round(float(m["expectancy_r"]), 4),
                "wf_delta_exp_r": round(float(m["expectancy_r"]) - float(base_m["expectancy_r"]), 4),
                "wf_pf": round(float(m["profit_factor"]), 3) if m.get("profit_factor") is not None else None,
                "wf_max_dd_r": round(float(m["max_dd_r"]), 3),
                "stress_15x_exp_r": round(float(ms["expectancy_r"]), 4),
                "holdout_trades": len(hold),
                "holdout_wr_pct": round(float(mh["win_rate_pct"]), 2) if hold else None,
                "holdout_exp_r": round(float(mh["expectancy_r"]), 4) if hold else None,
                "readiness_tier": tier,
            }
            if fn_name != "BASELINE" and tier in ("PRELIMINARY_OOS", "STRONGER_OOS_50PLUS", "ROBUST_OOS_100PLUS"):
                row["monte_carlo"] = _block_bootstrap_mc([float(t["net_r"]) for t in wf])
            high_sel_results.append(row)

    # 3. Genuine forward loss analysis & rolling windows
    loss_analysis = analyze_loss_patterns(sqlite_path)

    # 4. Record controlled learning event (NO automatic promotion!)
    run_id = f"p192-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    improved = [r for r in high_sel_results if r["filter"] != "BASELINE" and r["wf_delta_exp_r"] > 0 and r["readiness_tier"] in ("PRELIMINARY_OOS", "STRONGER_OOS_50PLUS", "ROBUST_OOS_100PLUS")]
    param_hash = hashlib.sha256(json.dumps(filter_names).encode("utf-8")).hexdigest()[:12]

    summary = {
        "run_id": run_id,
        "created_at_utc": now_iso,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "dataset_version": ds_ver,
        "validation_method": "3_FOLD_EXPANDING_WF_6BAR_EMBARGO_PLUS_20PCT_UNTOUCHED_HOLDOUT",
        "reclassified_phase19_1_tiers": reclassified_tiers,
        "holdout_failed_count": len(holdout_failed_examples),
        "holdout_failed_examples": holdout_failed_examples,
        "high_selectivity_experiments": high_sel_results,
        "improved_validated_challengers": improved,
        "loss_analysis": loss_analysis,
        "win_rate_target_70_80_status": "ACHIEVED" if any(r["wf_wr_pct"] >= 70.0 and r["readiness_tier"] in ("STRONGER_OOS_50PLUS", "ROBUST_OOS_100PLUS") for r in high_sel_results) else "TARGET_NOT_ACHIEVED",
        "auto_promotion_applied": False,
    }

    with sq.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cf_phase19_2_research (run_id, created_at_utc, dataset_version, summary_json) VALUES (?, ?, ?, ?)",
            (run_id, now_iso, ds_ver, json.dumps(summary)),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO cf_learning_events (
                event_id, created_at_utc, event_type, champion_strategy, challenger_strategy,
                dataset_hash, param_hash, reason, supporting_outcomes_count,
                validation_summary_json, promotion_decision
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"le-{run_id}",
                now_iso,
                "CONTROLLED_HIGH_SELECTIVITY_RESEARCH",
                "CF_TREND_FOLLOWING:v1.0.0",
                "H1_H2_H3_H4_CHALLENGERS",
                ds_ver,
                param_hash,
                f"Evaluated {len(high_sel_results)} 3-fold WF experiments + {loss_analysis['resolved_total']} forward SHADOW outcomes; {len(improved)} challengers improved OOS+holdout.",
                int(loss_analysis["resolved_total"]),
                json.dumps({"improved_count": len(improved), "holdout_failed_reclassified": len(holdout_failed_examples)}),
                "KEEP_RESEARCH_ONLY_NO_AUTO_PROMOTION",
            ),
        )
    return summary

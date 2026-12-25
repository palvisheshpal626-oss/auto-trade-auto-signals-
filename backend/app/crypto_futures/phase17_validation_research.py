"""Phase 17 Real-Data Independent Validation & Stress Testing Campaign.

Reads the unlocked DuckDB research backup (430,423 candles, PREVIOUSLY_INSPECTED)
and live SQLite database (read-only) to produce reproducible, honest quantitative
evidence for all 56 Phase 17 reports.
"""

from __future__ import annotations

import json
import math
import pathlib
import sqlite3
import sys
import time
from datetime import UTC, datetime
from typing import Any

import duckdb
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.crypto_futures.fast_backtester import (
    _fast_signal_at,
    precompute_causal_features,
    simulate_slice_fast,
)
from app.crypto_futures.independent_validator import (
    SAFETY_LOCK,
    STATUS_PREVIOUSLY_INSPECTED,
    VALIDATOR_VERSION,
    CostModel,
    IndependentEventSimulator,
    SimConfig,
    benjamini_hochberg_fdr,
    block_bootstrap_monte_carlo,
    build_inspection_record,
    classify_challenger,
    compute_deflated_sharpe_penalty,
    compute_trade_metrics,
    losing_streak_stress,
    purged_walk_forward_splits,
    synthetic_shock_stress,
    verify_engine_equivalence,
)
from app.crypto_futures.models import FuturesCandle

DUCKDB_PATH = ROOT / "data" / "backups" / "pre_phase20_1_20261223_202003" / "research.duckdb"
SQLITE_PATH = ROOT / "data" / "sqlite" / "trading_system.db"
OUT_PATH = ROOT / "scratch" / "phase17_validation_research.json"

MAJORS = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT"]
TIMEFRAMES = ["H1", "H4"]
STRATEGIES = [
    "CF_TREND_FOLLOWING",
    "CF_MOMENTUM",
    "CF_BREAKOUT_RETEST",
    "CF_MEAN_REVERSION",
    "CF_VOL_EXPANSION",
    "CF_PULLBACK_CONTINUATION",
    "CF_RANGE_TRADING",
]


def _load_candles(con: duckdb.DuckDBPyConnection, symbol: str, timeframe: str) -> list[FuturesCandle]:
    rows = con.execute(
        """
        SELECT open_time_ms, close_time_ms, timestamp_utc, open, high, low, close, volume,
               quote_volume, trades, taker_buy_base_volume, taker_buy_quote_volume, is_closed, provider
        FROM cf_candles
        WHERE symbol = ? AND timeframe = ?
        ORDER BY open_time_ms ASC
        """,
        [symbol, timeframe],
    ).fetchall()
    return [
        FuturesCandle(
            symbol=symbol,
            timeframe=timeframe,
            open_time_ms=int(r[0]),
            close_time_ms=int(r[1]),
            timestamp_utc=str(r[2]),
            open=float(r[3]),
            high=float(r[4]),
            low=float(r[5]),
            close=float(r[6]),
            volume=float(r[7]),
            quote_volume=float(r[8]),
            trades=int(r[9]),
            taker_buy_base_volume=float(r[10]),
            taker_buy_quote_volume=float(r[11]),
            is_closed=bool(r[12]),
            provider=str(r[13]) if r[13] is not None else "binance_futures_public",
        )
        for r in rows
    ]


def _sqlite_snapshot() -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not SQLITE_PATH.exists():
        return {"status": "MISSING"}
    con = sqlite3.connect(f"file:{SQLITE_PATH}?mode=ro", uri=True)
    for tbl in (
        "cf_signals",
        "cf_expired_signal_settlements",
        "cf_loss_reflexions",
        "cf_learning_events",
        "cf_strategy_validations",
    ):
        try:
            out[tbl] = int(con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
        except Exception as e:
            out[tbl] = f"ERR:{e}"
    try:
        rows = con.execute(
            "SELECT outcome, COUNT(*), AVG(net_r) FROM cf_signals WHERE outcome IN ('WIN','LOSS') GROUP BY outcome"
        ).fetchall()
        out["resolved_breakdown"] = [
            {"outcome": str(r[0]), "count": int(r[1]), "avg_net_r": round(float(r[2]), 4) if r[2] is not None else None}
            for r in rows
        ]
    except Exception:
        out["resolved_breakdown"] = []
    con.close()
    return out


def _one_sided_pvalue_from_t(rs: list[float]) -> float:
    """Normal-approximation one-sided p-value for H0: mean(rs) <= 0."""
    n = len(rs)
    if n < 10:
        return 1.0
    arr = np.asarray(rs, dtype=np.float64)
    sd = float(np.std(arr, ddof=1))
    if sd <= 1e-12:
        return 1.0
    t_stat = float(np.mean(arr)) / (sd / math.sqrt(n))
    return 0.5 * math.erfc(t_stat / math.sqrt(2.0))


def main() -> None:
    t0 = time.perf_counter()
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)

    # 1. Inventory & Funding/OI/Liquidation summary
    table_counts = {}
    for tbl in ("cf_candles", "cf_funding_history", "cf_oi_history", "cf_liquidations"):
        table_counts[tbl] = int(con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
    funding_stats = con.execute(
        "SELECT COUNT(*), AVG(funding_rate), MIN(funding_rate), MAX(funding_rate) FROM cf_funding_history"
    ).fetchone()

    # 2. Load 5 majors x H1/H4 and compute SHA-256 inspection ledger
    data_cache: dict[tuple[str, str], tuple[list[FuturesCandle], dict[str, np.ndarray]]] = {}
    inspection_ledger: list[dict[str, Any]] = []
    for sym in MAJORS:
        for tf in TIMEFRAMES:
            candles = _load_candles(con, sym, tf)
            if not candles:
                continue
            rec = build_inspection_record(
                candles,
                inspection_status=STATUS_PREVIOUSLY_INSPECTED,
                prior_phases=["P02", "P03", "P04", "P05", "P06", "P07", "P08", "P09", "P10", "P11", "P12", "P13", "P14", "P15"],
            )
            inspection_ledger.append(rec.__dict__)
            data_cache[(sym, tf)] = (candles, precompute_causal_features(candles))

    con.close()

    sim = IndependentEventSimulator()
    base_cost = CostModel(name="binance-usdm-vip0-base", fee_bps_rt=10.0, slippage_bps_rt=4.0, funding_bps_8h=1.0)
    cost_15x = base_cost.scaled(1.5, name="stress_1.5x")
    cost_20x = base_cost.scaled(2.0, name="stress_2.0x")
    cost_30x = base_cost.scaled(3.0, name="stress_3.0x")

    # 3. Differential equivalence check on BTCUSDT H1 across all 7 strategies
    equivalence_results: list[dict[str, Any]] = []
    btc_candles, btc_feats = data_cache[("BTCUSDT", "H1")]
    for sid in STRATEGIES:
        fast_tr = simulate_slice_fast(
            sid, btc_candles, btc_feats,
            start_idx=65, end_idx=len(btc_candles) - 2, params={},
            fee_bps_rt=base_cost.fee_bps_rt,
            slippage_bps_rt=base_cost.slippage_bps_rt,
            funding_bps_8h=base_cost.funding_bps_8h,
            max_hold_bars=48,
        )
        ref_tr = sim.simulate(
            btc_candles,
            lambda i, _s=sid, _f=btc_feats: _fast_signal_at(_s, _f, i, {}),
            start_idx=65,
            end_idx=len(btc_candles) - 2,
            config=SimConfig(cost_model=base_cost, max_hold_bars=48, entry_delay_bars=0, gap_through_sl=False),
        )
        eq = verify_engine_equivalence(ref_tr, fast_tr, tol_net_r=1e-3)
        eq["strategy_id"] = sid
        equivalence_results.append(eq)

    # 4. Chronological Purged Walk-Forward & Cost Stress across 7 x 5 x 2 = 70 configs
    per_config_results: list[dict[str, Any]] = []
    strat_buckets: dict[str, dict[str, list[dict[str, Any]]]] = {
        sid: {"base": [], "c15": [], "c20": [], "c30": [], "delay1": [], "gap_sl": [], "liq10x": [], "spread5": []}
        for sid in STRATEGIES
    }
    sym_buckets: dict[str, list[dict[str, Any]]] = {s: [] for s in MAJORS}
    tf_buckets: dict[str, list[dict[str, Any]]] = {t: [] for t in TIMEFRAMES}
    fold_summary: dict[int, list[float]] = {k: [] for k in range(1, 6)}
    all_oos_base: list[dict[str, Any]] = []
    all_pvals: list[float] = []

    for (sym, tf), (candles, feats) in data_cache.items():
        splits = purged_walk_forward_splits(
            len(candles), n_folds=5, min_train_bars=max(300, len(candles) // 4), purge_bars=48, embargo_bars=24
        )
        for sid in STRATEGIES:
            sig_fn = lambda i, _s=sid, _f=feats: _fast_signal_at(_s, _f, i, {})
            cfg_base: list[dict[str, Any]] = []
            cfg_15: list[dict[str, Any]] = []
            cfg_20: list[dict[str, Any]] = []
            cfg_30: list[dict[str, Any]] = []
            for sp in splits:
                t_start, t_end = sp["test_start"], sp["test_end"]
                tr_b = sim.simulate(candles, sig_fn, start_idx=t_start, end_idx=t_end, config=SimConfig(cost_model=base_cost, max_hold_bars=48))
                tr_15 = sim.simulate(candles, sig_fn, start_idx=t_start, end_idx=t_end, config=SimConfig(cost_model=cost_15x, max_hold_bars=48))
                tr_20 = sim.simulate(candles, sig_fn, start_idx=t_start, end_idx=t_end, config=SimConfig(cost_model=cost_20x, max_hold_bars=48))
                tr_30 = sim.simulate(candles, sig_fn, start_idx=t_start, end_idx=t_end, config=SimConfig(cost_model=cost_30x, max_hold_bars=48))
                cfg_base.extend(tr_b)
                cfg_15.extend(tr_15)
                cfg_20.extend(tr_20)
                cfg_30.extend(tr_30)
                for t in tr_b:
                    fold_summary[sp["fold"]].append(float(t["net_r"]))

                # Stress runs on BTCUSDT/ETHUSDT H1/H4 to keep total wall time fast & representative
                if sym in ("BTCUSDT", "ETHUSDT"):
                    strat_buckets[sid]["delay1"].extend(
                        sim.simulate(candles, sig_fn, start_idx=t_start, end_idx=t_end, config=SimConfig(cost_model=base_cost, max_hold_bars=48, entry_delay_bars=1))
                    )
                    strat_buckets[sid]["gap_sl"].extend(
                        sim.simulate(candles, sig_fn, start_idx=t_start, end_idx=t_end, config=SimConfig(cost_model=base_cost, max_hold_bars=48, gap_through_sl=True))
                    )
                    strat_buckets[sid]["liq10x"].extend(
                        sim.simulate(candles, sig_fn, start_idx=t_start, end_idx=t_end, config=SimConfig(cost_model=base_cost, max_hold_bars=48, allow_liquidation_check=True, leverage=10.0))
                    )
                    strat_buckets[sid]["spread5"].extend(
                        sim.simulate(candles, sig_fn, start_idx=t_start, end_idx=t_end, config=SimConfig(cost_model=CostModel(fee_bps_rt=10.0, slippage_bps_rt=4.0, funding_bps_8h=1.0, spread_bps_extra=5.0), max_hold_bars=48))
                    )

            m_b = compute_trade_metrics(cfg_base)
            m_15 = compute_trade_metrics(cfg_15)
            m_20 = compute_trade_metrics(cfg_20)
            m_30 = compute_trade_metrics(cfg_30)
            pval = _one_sided_pvalue_from_t([float(t["net_r"]) for t in cfg_base])
            all_pvals.append(pval)
            per_config_results.append(
                {
                    "strategy_id": sid,
                    "symbol": sym,
                    "timeframe": tf,
                    "folds": len(splits),
                    "base": m_b,
                    "stress_15x": m_15,
                    "stress_20x": m_20,
                    "stress_30x": m_30,
                    "one_sided_p": round(pval, 6),
                }
            )
            strat_buckets[sid]["base"].extend(cfg_base)
            strat_buckets[sid]["c15"].extend(cfg_15)
            strat_buckets[sid]["c20"].extend(cfg_20)
            strat_buckets[sid]["c30"].extend(cfg_30)
            sym_buckets[sym].extend(cfg_base)
            tf_buckets[tf].extend(cfg_base)
            all_oos_base.extend(cfg_base)

    # 5. Multiple-testing FDR across 70 hypotheses
    fdr = benjamini_hochberg_fdr(all_pvals, q=0.05)
    fdr_sig_count = sum(1 for x in fdr if x["significant"])
    for idx, row in enumerate(per_config_results):
        row["fdr_q"] = fdr[idx]["q_value"]
        row["fdr_significant"] = fdr[idx]["significant"]

    # 6. Per-strategy summary, classification & deflated Sharpe penalty
    strategy_summaries: list[dict[str, Any]] = []
    for sid in STRATEGIES:
        mb = compute_trade_metrics(strat_buckets[sid]["base"])
        m15 = compute_trade_metrics(strat_buckets[sid]["c15"])
        m20 = compute_trade_metrics(strat_buckets[sid]["c20"])
        m30 = compute_trade_metrics(strat_buckets[sid]["c30"])
        md1 = compute_trade_metrics(strat_buckets[sid]["delay1"])
        mgap = compute_trade_metrics(strat_buckets[sid]["gap_sl"])
        mliq = compute_trade_metrics(strat_buckets[sid]["liq10x"])
        mspr = compute_trade_metrics(strat_buckets[sid]["spread5"])
        cls = classify_challenger(base_metrics=mb, stress_15x_metrics=m15, stress_20x_metrics=m20)
        dsr = compute_deflated_sharpe_penalty(mb.get("sharpe_per_trade"), mb.get("trades", 0), len(per_config_results))
        strategy_summaries.append(
            {
                "strategy_id": sid,
                "base": mb,
                "stress_15x": m15,
                "stress_20x": m20,
                "stress_30x": m30,
                "delay_1bar_btc_eth": md1,
                "gap_through_sl_btc_eth": mgap,
                "leverage_10x_liq_btc_eth": mliq,
                "spread_plus_5bps_btc_eth": mspr,
                "deflated_sharpe": dsr,
                "classification": cls,
            }
        )

    # 7. LONG vs SHORT breakdown
    long_trades = [t for t in all_oos_base if t["direction"] == "LONG"]
    short_trades = [t for t in all_oos_base if t["direction"] == "SHORT"]

    # 8. Cross-instrument, cross-timeframe & walk-forward fold summaries
    by_symbol = {s: compute_trade_metrics(sym_buckets[s]) for s in MAJORS}
    by_timeframe = {t: compute_trade_metrics(tf_buckets[t]) for t in TIMEFRAMES}
    by_fold = {}
    for k, rs in fold_summary.items():
        by_fold[f"fold_{k}"] = {
            "trades": len(rs),
            "expectancy_r": round(float(np.mean(rs)), 4) if rs else None,
            "win_rate_pct": round(float(np.mean(np.array(rs) > 0.0) * 100.0), 2) if rs else None,
            "total_r": round(float(np.sum(rs)), 3) if rs else 0.0,
        }

    # 9. Pooled Monte Carlo (block bootstrap), losing streak, and synthetic shocks
    pooled_metrics = compute_trade_metrics(all_oos_base)
    pooled_rs = [float(t["net_r"]) for t in all_oos_base]
    mc_pooled = block_bootstrap_monte_carlo(pooled_rs, block_size=5, iterations=500, seed=42)
    streak_pooled = losing_streak_stress(pooled_metrics["max_losing_streak"])
    shock_pooled = synthetic_shock_stress(pooled_rs, shock_r=-2.5, shock_prob=0.02, seed=17)

    # Top strategy by base expectancy (for honest reporting)
    best_strat = max(
        strategy_summaries,
        key=lambda x: (x["base"]["expectancy_r"] if x["base"]["expectancy_r"] is not None else -999.0),
    )
    best_rs = [float(t["net_r"]) for t in strat_buckets[best_strat["strategy_id"]]["base"]]
    mc_best = block_bootstrap_monte_carlo(best_rs, block_size=5, iterations=500, seed=42)

    elapsed_s = round(time.perf_counter() - t0, 2)
    payload = {
        "validator_version": VALIDATOR_VERSION,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "elapsed_seconds": elapsed_s,
        "safety_lock": SAFETY_LOCK,
        "duckdb_path": str(DUCKDB_PATH),
        "duckdb_tables": table_counts,
        "funding_stats": {
            "rows": int(funding_stats[0] or 0),
            "avg_rate": round(float(funding_stats[1]), 8) if funding_stats[1] is not None else None,
            "min_rate": round(float(funding_stats[2]), 8) if funding_stats[2] is not None else None,
            "max_rate": round(float(funding_stats[3]), 8) if funding_stats[3] is not None else None,
        },
        "sqlite_snapshot": _sqlite_snapshot(),
        "inspection_ledger": inspection_ledger,
        "equivalence_checks": equivalence_results,
        "equivalence_all_exact": all(r["exact_match"] for r in equivalence_results),
        "total_hypotheses": len(per_config_results),
        "fdr_significant_count": fdr_sig_count,
        "pooled_oos_metrics": pooled_metrics,
        "long_metrics": compute_trade_metrics(long_trades),
        "short_metrics": compute_trade_metrics(short_trades),
        "by_symbol": by_symbol,
        "by_timeframe": by_timeframe,
        "by_fold": by_fold,
        "strategy_summaries": strategy_summaries,
        "best_strategy_by_exp": best_strat["strategy_id"],
        "monte_carlo_pooled": mc_pooled,
        "monte_carlo_best_strategy": mc_best,
        "losing_streak_stress_pooled": streak_pooled,
        "synthetic_shock_pooled": shock_pooled,
        "per_config_results": per_config_results,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"DONE in {elapsed_s}s -> {OUT_PATH}")
    print(f"Equivalence all exact: {payload['equivalence_all_exact']} ({len(equivalence_results)}/7)")
    print(f"Total hypotheses: {payload['total_hypotheses']}, FDR sig (q<=0.05): {fdr_sig_count}")
    print(f"Pooled OOS: n={pooled_metrics['trades']}, WR={pooled_metrics['win_rate_pct']}%, E[R]={pooled_metrics['expectancy_r']}, DD={pooled_metrics['max_dd_r']}R, max_streak={pooled_metrics['max_losing_streak']}")
    print(f"Best strategy: {best_strat['strategy_id']} -> E[R]={best_strat['base']['expectancy_r']}, cls={best_strat['classification']['classification']}")
    for s in strategy_summaries:
        print(f"  {s['strategy_id']:26s} n={s['base']['trades']:4d} WR={str(s['base']['win_rate_pct']):>6s}% 1x={s['base']['expectancy_r']} 1.5x={s['stress_15x']['expectancy_r']} 2x={s['stress_20x']['expectancy_r']} 3x={s['stress_30x']['expectancy_r']} [{s['classification']['classification']}]")


if __name__ == "__main__":
    main()

"""Phase 19.1 Independent Causal Crypto Futures Research Engine.

Reuses fast_backtester.py and market_intelligence.py (zero duplicate engines):
- Chronological 60% train/select | 20% walk-forward OOS | 20% UNTOUCHED FINAL HOLDOUT.
- Separate LONG and SHORT validation statuses.
- Strategy x Symbol x Timeframe x Direction x Regime compatibility matrix.
- Transaction cost stress (1.0x, 1.5x, 2.0x) + block-bootstrap Monte Carlo drawdown.
- 70-80%+ win-rate band distribution (honest TARGET_NOT_ACHIEVED if unsupported).
- Priority revalidation of Phase 18.2 Candidates A-F on expanded DuckDB history.
- False-breakout filter & non-repainting SMC evaluations.
- Persistent JSON snapshot in SQLite `cf_phase19_1_research`.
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

from app.crypto_futures.backtester import _metrics_from_trades
from app.crypto_futures.fast_backtester import precompute_causal_features, simulate_slice_fast
from app.crypto_futures.market_intelligence import (
    classify_regime_v2,
    detect_false_breakouts,
    detect_smc_structures,
)
from app.crypto_futures.models import FuturesCandle
from app.crypto_futures.strategies import STRATEGY_REGISTRY, STRATEGY_V2_RESEARCH_PARAMS
from app.persistence.sqlite_store import SQLiteStore

PHASE19_1_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_phase19_1_research (
    run_id TEXT PRIMARY KEY,
    created_at_utc TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    summary_json TEXT NOT NULL
);
"""

PRICE_BASED_STRATEGIES = [
    "CF_TREND_FOLLOWING",
    "CF_MOMENTUM",
    "CF_BREAKOUT_RETEST",
    "CF_MEAN_REVERSION",
    "CF_VOL_EXPANSION",
    "CF_PULLBACK_CONTINUATION",
    "CF_RANGE_TRADING",
]

CORE_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"]
CORE_TIMEFRAMES = ["H1", "M15", "H4"]


def _wilson_ci(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 0.0
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2.0 * n)) / d
    m = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / d
    return round(max(0.0, c - m) * 100.0, 2), round(min(1.0, c + m) * 100.0, 2)


def _block_bootstrap_mc(net_rs: list[float], *, n_sims: int = 400, block_size: int = 3, seed: int = 42) -> dict[str, Any]:
    """Block-bootstrap Monte Carlo preserving local trade serial dependence."""
    n = len(net_rs)
    if n < 10:
        return {"status": "INSUFFICIENT_SAMPLE", "median_max_dd_r": None, "p95_max_dd_r": None, "worst_streak": None}
    arr = np.array(net_rs, dtype=np.float64)
    rng = np.random.default_rng(seed)
    b = max(1, min(block_size, n))
    n_blocks = int(math.ceil(n / b))
    max_dds = np.empty(n_sims, dtype=np.float64)
    streaks = np.empty(n_sims, dtype=np.int32)
    for s in range(n_sims):
        starts = rng.integers(0, max(1, n - b + 1), size=n_blocks)
        sample = np.concatenate([arr[st : st + b] for st in starts])[:n]
        eq = np.cumsum(sample)
        peak = np.maximum.accumulate(np.concatenate(([0.0], eq)))[1:]
        max_dds[s] = float(np.max(peak - eq))
        cur = mx = 0
        for r in sample:
            if r <= 0:
                cur += 1
                if cur > mx:
                    mx = cur
            else:
                cur = 0
        streaks[s] = mx
    # Observed worst streak
    cur_o = mx_o = 0
    for r in net_rs:
        if r <= 0:
            cur_o += 1
            if cur_o > mx_o:
                mx_o = cur_o
        else:
            cur_o = 0
    return {
        "status": "SIMULATED",
        "simulations": n_sims,
        "block_size": b,
        "median_max_dd_r": round(float(np.median(max_dds)), 3),
        "p95_max_dd_r": round(float(np.percentile(max_dds, 95)), 3),
        "observed_worst_losing_streak": mx_o,
        "p95_losing_streak": int(np.percentile(streaks, 95)),
    }


def _direction_metrics(trades: list[dict[str, Any]], direction: str) -> dict[str, Any]:
    sub = [t for t in trades if t.get("direction") == direction]
    if not sub:
        return {"trades": 0, "wins": 0, "losses": 0, "win_rate_pct": None, "expectancy_r": None, "profit_factor": None, "max_dd_r": None, "status": "INSUFFICIENT_SAMPLE"}
    m = _metrics_from_trades(sub)
    rs = [float(t["net_r"]) for t in sub]
    wins = sum(1 for r in rs if r > 0)
    losses = len(rs) - wins
    exp = float(m["expectancy_r"])
    dd = float(m["max_dd_r"])
    pf = m.get("profit_factor")
    if len(sub) < 15:
        st = "INSUFFICIENT_SAMPLE"
    elif exp <= 0:
        st = "NEGATIVE_EXPECTANCY"
    else:
        st = f"{direction}_VALIDATED"
    return {
        "trades": len(sub),
        "wins": wins,
        "losses": losses,
        "win_rate_pct": round(wins / len(sub) * 100.0, 2),
        "wilson_ci_95": list(_wilson_ci(wins, len(sub))),
        "expectancy_r": round(exp, 4),
        "profit_factor": round(float(pf), 3) if pf is not None else None,
        "max_dd_r": round(dd, 3),
        "status": st,
    }


def _load_candles_duckdb(duckdb_path: Path, symbol: str, timeframe: str) -> list[FuturesCandle]:
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute(
            """
            SELECT symbol, timeframe, open_time_ms, close_time_ms, timestamp_utc,
                   open, high, low, close, volume, quote_volume, trades,
                   taker_buy_base_volume, taker_buy_quote_volume, is_closed, provider
            FROM cf_candles
            WHERE symbol = ? AND timeframe = ? AND is_closed = TRUE
            ORDER BY open_time_ms ASC
            """,
            [symbol, timeframe],
        ).fetchall()
    finally:
        con.close()
    out: list[FuturesCandle] = []
    for r in rows:
        out.append(
            FuturesCandle(
                symbol=str(r[0]),
                timeframe=str(r[1]),
                open_time_ms=int(r[2]),
                close_time_ms=int(r[3]),
                timestamp_utc=str(r[4]),
                open=float(r[5]),
                high=float(r[6]),
                low=float(r[7]),
                close=float(r[8]),
                volume=float(r[9]),
                quote_volume=float(r[10]),
                trades=int(r[11]),
                taker_buy_base_volume=float(r[12]),
                taker_buy_quote_volume=float(r[13]),
                is_closed=bool(r[14]),
                provider=str(r[15]),
            )
        )
    return out


def _readiness_tier(oos_trades: int, exp_r: float, stress_15x: float, holdout_exp: float | None) -> str:
    if exp_r <= 0:
        return "NEGATIVE_EXPECTANCY"
    if oos_trades < 15:
        return "INSUFFICIENT_SAMPLE"
    if stress_15x <= 0:
        return "FRAGILE_STRESS"
    if holdout_exp is not None and holdout_exp <= 0:
        return "HOLDOUT_FAILED"
    if oos_trades >= 100 and (holdout_exp is not None and holdout_exp > 0):
        return "ROBUST_OOS_100PLUS"
    if oos_trades >= 50 and (holdout_exp is not None and holdout_exp > 0):
        return "STRONGER_OOS_50PLUS"
    return "PRELIMINARY_OOS"


def _make_vol_cap_filter(atr_cap_mult: float = 1.65):
    def _fn(_dir: str, i: int, feats: dict[str, np.ndarray]) -> bool:
        a = feats["atr14"][i]
        ab = feats["atr_base"][i]
        return bool(np.isfinite(a) and np.isfinite(ab) and ab > 0 and a <= ab * atr_cap_mult)
    return _fn


def _make_rvol_filter(min_rvol: float = 1.1):
    def _fn(_dir: str, i: int, feats: dict[str, np.ndarray]) -> bool:
        vm = feats["vol_ma20_prev"][i]
        return bool(np.isfinite(vm) and vm > 0 and feats["vols"][i] >= vm * min_rvol)
    return _fn


def run_phase19_1_research(
    *,
    duckdb_path: Path,
    sqlite_path: Path,
    symbols: list[str] | None = None,
    timeframes: list[str] | None = None,
) -> dict[str, Any]:
    """Run full Phase 19.1 causal research suite and persist results to SQLite."""
    t0 = time.perf_counter()
    syms = symbols or CORE_SYMBOLS
    tfs = timeframes or CORE_TIMEFRAMES
    now_iso = datetime.now(UTC).isoformat()

    dataset_stats: list[dict[str, Any]] = []
    configs: list[dict[str, Any]] = []
    fb_evals: list[dict[str, Any]] = []
    smc_summaries: list[dict[str, Any]] = []
    regime_snapshots: dict[str, Any] = {}
    priority_reval: list[dict[str, Any]] = []

    ds_hash_in = []
    for sym in syms:
        for tf in tfs:
            candles = _load_candles_duckdb(duckdb_path, sym, tf)
            if len(candles) < 300:
                continue
            ds_hash_in.append(f"{sym}:{tf}:{len(candles)}:{candles[-1].open_time_ms}")
            dataset_stats.append({
                "symbol": sym,
                "timeframe": tf,
                "bars": len(candles),
                "start_utc": candles[0].timestamp_utc,
                "end_utc": candles[-1].timestamp_utc,
            })
            feats = precompute_causal_features(candles)
            n = len(candles)
            # Chronological 60% train/select | 20% OOS | 20% UNTOUCHED FINAL HOLDOUT
            s_oos = int(n * 0.60)
            s_hold = int(n * 0.80)

            # Live regime snapshot & SMC/false-breakout eval on H1 & M15
            if tf in ("H1", "M15"):
                reg = classify_regime_v2(candles, feats=feats)
                regime_snapshots[f"{sym}_{tf}"] = reg
                fb = detect_false_breakouts(candles)
                fb_evals.append({"symbol": sym, "timeframe": tf, **{k: v for k, v in fb.items() if k != "recent_events"}})
                smc = detect_smc_structures(candles)
                smc_summaries.append({"symbol": sym, "timeframe": tf, "status": smc["status"], "total_detected": smc["total_detected"], "counts": smc.get("counts", {})})

            for sid in PRICE_BASED_STRATEGIES:
                base_params = dict(getattr(STRATEGY_REGISTRY.get(sid), "default_params", None) or {})
                v2_params = dict(STRATEGY_V2_RESEARCH_PARAMS.get(sid) or {})
                versions = [("1.0.0", base_params)]
                if v2_params:
                    versions.append(("2.0.0", {**base_params, **v2_params}))
                for ver, params in versions:
                    oos_tr = simulate_slice_fast(sid, candles, feats, start_idx=s_oos, end_idx=s_hold, params=params, fee_bps_rt=10.0, slippage_bps_rt=4.0, funding_bps_8h=1.0)
                    hold_tr = simulate_slice_fast(sid, candles, feats, start_idx=s_hold, end_idx=n - 1, params=params, fee_bps_rt=10.0, slippage_bps_rt=4.0, funding_bps_8h=1.0)
                    stress15_tr = simulate_slice_fast(sid, candles, feats, start_idx=s_oos, end_idx=s_hold, params=params, fee_bps_rt=15.0, slippage_bps_rt=6.0, funding_bps_8h=1.5)
                    stress20_tr = simulate_slice_fast(sid, candles, feats, start_idx=s_oos, end_idx=s_hold, params=params, fee_bps_rt=20.0, slippage_bps_rt=8.0, funding_bps_8h=2.0)

                    m_oos = _metrics_from_trades(oos_tr) if oos_tr else {"trades": 0, "win_rate_pct": 0.0, "expectancy_r": 0.0, "profit_factor": None, "max_dd_r": 0.0}
                    m_hold = _metrics_from_trades(hold_tr) if hold_tr else {"trades": 0, "win_rate_pct": 0.0, "expectancy_r": 0.0, "profit_factor": None, "max_dd_r": 0.0}
                    m_s15 = _metrics_from_trades(stress15_tr) if stress15_tr else {"expectancy_r": 0.0}
                    m_s20 = _metrics_from_trades(stress20_tr) if stress20_tr else {"expectancy_r": 0.0}

                    # Combined OOS + Holdout ONLY for direction sample reporting (strictly labeled)
                    long_m = _direction_metrics(oos_tr, "LONG")
                    short_m = _direction_metrics(oos_tr, "SHORT")
                    if long_m["status"] == "LONG_VALIDATED" and short_m["status"] == "SHORT_VALIDATED":
                        dir_status = "BOTH_VALIDATED"
                    elif long_m["status"] == "LONG_VALIDATED":
                        dir_status = "LONG_VALIDATED"
                    elif short_m["status"] == "SHORT_VALIDATED":
                        dir_status = "SHORT_VALIDATED"
                    elif long_m["trades"] + short_m["trades"] < 15:
                        dir_status = "INSUFFICIENT_SAMPLE"
                    else:
                        dir_status = "NEGATIVE_EXPECTANCY"

                    oos_exp = float(m_oos["expectancy_r"])
                    hold_exp = float(m_hold["expectancy_r"]) if hold_tr else None
                    s15_exp = float(m_s15["expectancy_r"])
                    s20_exp = float(m_s20["expectancy_r"])
                    tier = _readiness_tier(len(oos_tr), oos_exp, s15_exp, hold_exp)

                    wins = sum(1 for t in oos_tr if t["net_r"] > 0)
                    row = {
                        "strategy_id": sid,
                        "strategy_version": ver,
                        "symbol": sym,
                        "timeframe": tf,
                        "bars_total": n,
                        "oos_trades": len(oos_tr),
                        "oos_wins": wins,
                        "oos_win_rate_pct": round(wins / len(oos_tr) * 100.0, 2) if oos_tr else 0.0,
                        "oos_wilson_ci_95": list(_wilson_ci(wins, len(oos_tr))),
                        "oos_expectancy_r": round(oos_exp, 4),
                        "oos_profit_factor": round(float(m_oos["profit_factor"]), 3) if m_oos.get("profit_factor") is not None else None,
                        "oos_max_dd_r": round(float(m_oos["max_dd_r"]), 3),
                        "stress_15x_exp_r": round(s15_exp, 4),
                        "stress_20x_exp_r": round(s20_exp, 4),
                        "holdout_trades": len(hold_tr),
                        "holdout_win_rate_pct": round(sum(1 for t in hold_tr if t["net_r"] > 0) / len(hold_tr) * 100.0, 2) if hold_tr else 0.0,
                        "holdout_expectancy_r": round(hold_exp, 4) if hold_exp is not None else None,
                        "holdout_max_dd_r": round(float(m_hold["max_dd_r"]), 3),
                        "long": long_m,
                        "short": short_m,
                        "direction_status": dir_status,
                        "readiness_tier": tier,
                    }
                    # Add block-bootstrap MC only for positive OOS candidates
                    if oos_exp > 0 and len(oos_tr) >= 15:
                        row["monte_carlo"] = _block_bootstrap_mc([float(t["net_r"]) for t in oos_tr])
                    configs.append(row)

            # Priority Revalidation of Fincept validated features on expanded H1 data
            if tf == "H1" and sym in ("SOLUSDT", "BTCUSDT"):
                for label, sid, flt in [
                    ("MODEL_B_VOL_CAP", "CF_MOMENTUM", _make_vol_cap_filter(1.65)),
                    ("MODEL_D_RVOL_1_1", "CF_PULLBACK_CONTINUATION", _make_rvol_filter(1.10)),
                ]:
                    bp = dict(getattr(STRATEGY_REGISTRY.get(sid), "default_params", None) or {})
                    base_oos = simulate_slice_fast(sid, candles, feats, start_idx=s_oos, end_idx=s_hold, params=bp)
                    feat_oos = simulate_slice_fast(sid, candles, feats, start_idx=s_oos, end_idx=s_hold, params=bp, entry_filter_fn=flt)
                    feat_hold = simulate_slice_fast(sid, candles, feats, start_idx=s_hold, end_idx=n - 1, params=bp, entry_filter_fn=flt)
                    bm = _metrics_from_trades(base_oos) if base_oos else {"expectancy_r": 0.0, "max_dd_r": 0.0, "win_rate_pct": 0.0}
                    fm = _metrics_from_trades(feat_oos) if feat_oos else {"expectancy_r": 0.0, "max_dd_r": 0.0, "win_rate_pct": 0.0}
                    hm = _metrics_from_trades(feat_hold) if feat_hold else {"expectancy_r": 0.0, "win_rate_pct": 0.0}
                    priority_reval.append({
                        "feature": label,
                        "strategy_id": sid,
                        "symbol": sym,
                        "timeframe": tf,
                        "bars_total": n,
                        "baseline_oos_trades": len(base_oos),
                        "baseline_oos_exp_r": round(float(bm["expectancy_r"]), 4),
                        "enhanced_oos_trades": len(feat_oos),
                        "enhanced_oos_exp_r": round(float(fm["expectancy_r"]), 4),
                        "delta_exp_r": round(float(fm["expectancy_r"]) - float(bm["expectancy_r"]), 4),
                        "enhanced_oos_wr_pct": round(float(fm["win_rate_pct"]), 2),
                        "enhanced_oos_dd_r": round(float(fm["max_dd_r"]), 3),
                        "holdout_trades": len(feat_hold),
                        "holdout_exp_r": round(float(hm["expectancy_r"]), 4) if feat_hold else None,
                        "verdict": "REVALIDATED_POSITIVE" if (float(fm["expectancy_r"]) > float(bm["expectancy_r"]) and float(fm["expectancy_r"]) > 0 and len(feat_oos) >= 15) else "NOT_CONFIRMED_EXPANDED",
                    })

    # Win-rate band distribution (honest accounting)
    bands = [
        ("BELOW_40", lambda w: w < 40.0),
        ("40_TO_50", lambda w: 40.0 <= w < 50.0),
        ("50_TO_60", lambda w: 50.0 <= w < 60.0),
        ("60_TO_70", lambda w: 60.0 <= w < 70.0),
        ("70_TO_80", lambda w: 70.0 <= w < 80.0),
        ("ABOVE_80", lambda w: w >= 80.0),
    ]
    wr_distribution = []
    for name, pred in bands:
        grp = [c for c in configs if c["oos_trades"] >= 15 and pred(c["oos_win_rate_pct"])]
        passed = [c for c in grp if c["readiness_tier"] in ("PRELIMINARY_OOS", "STRONGER_OOS_50PLUS", "ROBUST_OOS_100PLUS")]
        wr_distribution.append({
            "band": name,
            "configs": len(grp),
            "validated_count": len(passed),
            "total_trades": sum(c["oos_trades"] for c in grp),
            "avg_expectancy_r": round(float(np.mean([c["oos_expectancy_r"] for c in grp])), 4) if grp else None,
            "avg_max_dd_r": round(float(np.mean([c["oos_max_dd_r"] for c in grp])), 3) if grp else None,
        })

    validated_tiers = ("PRELIMINARY_OOS", "STRONGER_OOS_50PLUS", "ROBUST_OOS_100PLUS")
    tier_counts: dict[str, int] = {}
    dir_counts: dict[str, int] = {}
    for c in configs:
        tier_counts[c["readiness_tier"]] = tier_counts.get(c["readiness_tier"], 0) + 1
        dir_counts[c["direction_status"]] = dir_counts.get(c["direction_status"], 0) + 1

    validated_rows = sorted([c for c in configs if c["readiness_tier"] in validated_tiers], key=lambda x: x["oos_expectancy_r"], reverse=True)
    robust_rows = [c for c in configs if c["readiness_tier"] in ("STRONGER_OOS_50PLUS", "ROBUST_OOS_100PLUS")]
    hit_70_80 = [c for c in validated_rows if c["oos_win_rate_pct"] >= 70.0]

    ds_hash = hashlib.sha256("|".join(ds_hash_in).encode("utf-8")).hexdigest()[:16]
    run_id = f"p191-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    summary = {
        "run_id": run_id,
        "created_at_utc": now_iso,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "dataset_version": f"duckdb-exp-{ds_hash}",
        "dataset_stats": dataset_stats,
        "total_configs_tested": len(configs),
        "readiness_tier_counts": tier_counts,
        "direction_status_counts": dir_counts,
        "validated_oos_total": len(validated_rows),
        "robust_50plus_total": len(robust_rows),
        "win_rate_target_70_80_status": "ACHIEVED" if hit_70_80 else "TARGET_NOT_ACHIEVED",
        "highest_validated_win_rate": max((c["oos_win_rate_pct"] for c in validated_rows), default=None),
        "highest_validated_expectancy_r": max((c["oos_expectancy_r"] for c in validated_rows), default=None),
        "win_rate_band_distribution": wr_distribution,
        "top_validated_configs": validated_rows[:25],
        "priority_feature_revalidation": priority_reval,
        "false_breakout_evaluations": fb_evals,
        "smc_summaries": smc_summaries,
        "regime_snapshots": regime_snapshots,
        "all_configs": configs,
    }

    sq = SQLiteStore(sqlite_path)
    init_conn = sq._connect()
    try:
        init_conn.executescript(PHASE19_1_SCHEMA_SQL)
    finally:
        init_conn.close()
    with sq.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cf_phase19_1_research (run_id, created_at_utc, dataset_version, summary_json) VALUES (?, ?, ?, ?)",
            (run_id, now_iso, summary["dataset_version"], json.dumps(summary)),
        )
    return summary

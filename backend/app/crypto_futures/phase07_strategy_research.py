"""Phase 07 — Real DuckDB Multi-Strategy Competition, LONG/SHORT Separation & Selector Benchmark.

Uses strictly the unlocked DuckDB backup (`430,423` candles) across 5 majors x H1/H4.
Evaluates the real `STRATEGY_REGISTRY` (`v2.0.0` research params, `tp1_r >= 1.85`)
and compares selector policies causally with zero future leakage.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.crypto_futures.adaptive_strategy_selector import (
    REGIME_FAMILY_COMPATIBILITY,
    SELECTOR_VERSION,
    _map_phase06_to_futures_regime,
    wilson_ci,
)
from app.crypto_futures.regime_intelligence import classify_market_regime
from app.crypto_futures.research_19_1 import _load_candles_duckdb
from app.crypto_futures.strategies import STRATEGY_REGISTRY, STRATEGY_V2_RESEARCH_PARAMS

DUCKDB_BACKUP = Path(r"E:\AI tool for tr\data\backups\pre_phase20_1_20261223_202003\research.duckdb")
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT")
TIMEFRAMES = ("H1", "H4")
COST_BPS_1X = 15.0
MAX_HOLD = 36


def _stats(rs: list[float]) -> dict[str, Any]:
    if not rs:
        return {"n": 0, "w": 0, "l": 0, "flat": 0, "wr_pct": 0.0, "ci95": [0.0, 1.0], "exp_r": 0.0, "pf": 0.0, "total_r": 0.0, "max_dd_r": 0.0}
    a = np.asarray(rs, dtype=np.float64)
    w = int(np.sum(a > 0.05))
    l = int(np.sum(a < -0.05))
    fl = int(np.sum(np.abs(a) <= 0.05))
    gw = float(np.sum(a[a > 0]))
    gl = float(abs(np.sum(a[a < 0])))
    eq = pk = mdd = 0.0
    for r in a:
        eq += float(r)
        if eq > pk:
            pk = eq
        if pk - eq > mdd:
            mdd = pk - eq
    ci = list(wilson_ci(w, w + l))
    return {
        "n": int(a.size),
        "w": w,
        "l": l,
        "flat": fl,
        "wr_pct": round(w / max(w + l, 1) * 100.0, 2),
        "ci95": ci,
        "exp_r": round(float(np.mean(a)), 4),
        "pf": round(gw / gl, 3) if gl > 0 else (99.0 if gw > 0 else 0.0),
        "total_r": round(float(np.sum(a)), 2),
        "max_dd_r": round(mdd, 2),
    }


def _sim_trade(direction: str, entry_px: float, sl_px: float, tp_px: float, highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, start_j: int) -> tuple[float, int] | None:
    risk = (entry_px - sl_px) if direction == "LONG" else (sl_px - entry_px)
    if entry_px <= 0 or risk <= 0:
        return None
    n = len(closes)
    gross_r = None
    exit_j = min(n - 1, start_j + MAX_HOLD - 1)
    for j in range(start_j, min(n, start_j + MAX_HOLD)):
        if direction == "LONG":
            if lows[j] <= sl_px:
                gross_r, exit_j = -1.0, j
                break
            if highs[j] >= tp_px:
                gross_r, exit_j = (tp_px - entry_px) / risk, j
                break
        else:
            if highs[j] >= sl_px:
                gross_r, exit_j = -1.0, j
                break
            if lows[j] <= tp_px:
                gross_r, exit_j = (entry_px - tp_px) / risk, j
                break
    if gross_r is None:
        lc = float(closes[exit_j])
        gross_r = ((lc - entry_px) / risk) if direction == "LONG" else ((entry_px - lc) / risk)
    cost_r = COST_BPS_1X / ((risk / entry_px) * 10_000.0)
    return float(gross_r - cost_r), float(gross_r - 2.0 * cost_r), exit_j


def run_phase07_research() -> dict[str, Any]:
    by_strat_dir_1x: dict[str, list[float]] = {}
    by_strat_dir_2x: dict[str, list[float]] = {}
    insufficient_data_counts: dict[str, int] = {}

    # Selector benchmark pools
    sel_1x: dict[str, list[float]] = {
        "A_all_ohlcv_candidates": [],
        "B_regime_compatible_only": [],
        "C_no_conflict_best_raw": [],
        "D_causal_prior_exp_positive": [],
    }
    sel_2x: dict[str, list[float]] = {k: [] for k in sel_1x}
    # Strictly causal settled outcome history for Policy D (append ONLY after exit bar passed!)
    prior_hist: dict[str, list[float]] = {}
    pending_updates: list[tuple[int, str, float]] = []

    ohlcv_strats = [
        (sid, s)
        for sid, s in sorted(STRATEGY_REGISTRY.items())
        if not s.requires_derivatives and not s.requires_orderflow and sid != "CF_MTF_CONFLUENCE"
    ]
    feed_strats = [
        sid
        for sid, s in sorted(STRATEGY_REGISTRY.items())
        if s.requires_derivatives or s.requires_orderflow or sid == "CF_MTF_CONFLUENCE"
    ]

    for sym in SYMBOLS:
        for tf in TIMEFRAMES:
            candles = _load_candles_duckdb(DUCKDB_BACKUP, sym, tf)
            if len(candles) < 300:
                continue
            dicts = [
                {"open": float(c.open), "high": float(c.high), "low": float(c.low), "close": float(c.close), "volume": float(c.volume), "timestamp_utc": str(c.timestamp_utc)}
                for c in candles
            ]
            opens = np.array([c["open"] for c in dicts], dtype=np.float64)
            highs = np.array([c["high"] for c in dicts], dtype=np.float64)
            lows = np.array([c["low"] for c in dicts], dtype=np.float64)
            closes = np.array([c["close"] for c in dicts], dtype=np.float64)
            vols = np.array([c["volume"] for c in dicts], dtype=np.float64)

            n = len(closes)
            prior_hist = {}
            pending_updates = []
            # Step every 4 bars to reduce overlap & keep runtime fast
            for i in range(120, n - MAX_HOLD - 2, 4):
                # Flush strictly settled prior outcomes (exit_j <= i)
                still_pending = []
                for ex_j, key, net_r in pending_updates:
                    if ex_j <= i:
                        prior_hist.setdefault(key, []).append(net_r)
                    else:
                        still_pending.append((ex_j, key, net_r))
                pending_updates = still_pending

                reg = classify_market_regime(
                    symbol=sym, timeframe=tf, candles=dicts[max(0, i - 180) : i + 1],
                    enable_hmm=False, enable_garch=False,
                )
                p_reg = reg["primary_regime"]
                f_reg = _map_phase06_to_futures_regime(p_reg)
                compat_fams = REGIME_FAMILY_COMPATIBILITY.get(p_reg, set())

                bar_c = closes[max(0, i - 180) : i + 1]
                bar_h = highs[max(0, i - 180) : i + 1]
                bar_l = lows[max(0, i - 180) : i + 1]
                bar_v = vols[max(0, i - 180) : i + 1]

                long_cands = []
                short_cands = []

                for sid, strat in ohlcv_strats:
                    params = STRATEGY_V2_RESEARCH_PARAMS.get(sid)
                    res = strat.evaluate_bars(bar_c, bar_h, bar_l, bar_v, regime=f_reg, params=params)
                    if res.direction not in ("LONG", "SHORT") or res.stop_loss is None or res.tp1 is None:
                        continue
                    sim = _sim_trade(res.direction, float(opens[i + 1]), float(res.stop_loss), float(res.tp1), highs, lows, closes, i + 1)
                    if sim is None:
                        continue
                    n1, n2, ex_j = sim
                    k = f"{sid}|{res.direction}"
                    by_strat_dir_1x.setdefault(k, []).append(n1)
                    by_strat_dir_2x.setdefault(k, []).append(n2)
                    sel_1x["A_all_ohlcv_candidates"].append(n1)
                    sel_2x["A_all_ohlcv_candidates"].append(n2)
                    pending_updates.append((ex_j, k, n1))

                    fam_ok = strat.family in compat_fams
                    if fam_ok:
                        sel_1x["B_regime_compatible_only"].append(n1)
                        sel_2x["B_regime_compatible_only"].append(n2)

                    rec = (res.raw_strength, fam_ok, k, n1, n2)
                    if res.direction == "LONG":
                        long_cands.append(rec)
                    else:
                        short_cands.append(rec)

                for sid in feed_strats:
                    insufficient_data_counts[sid] = insufficient_data_counts.get(sid, 0) + 1

                # Policy C: no opposite conflict, pick top raw_strength candidate
                if long_cands and not short_cands:
                    best = max(long_cands, key=lambda x: x[0])
                    sel_1x["C_no_conflict_best_raw"].append(best[3])
                    sel_2x["C_no_conflict_best_raw"].append(best[4])
                elif short_cands and not long_cands:
                    best = max(short_cands, key=lambda x: x[0])
                    sel_1x["C_no_conflict_best_raw"].append(best[3])
                    sel_2x["C_no_conflict_best_raw"].append(best[4])

                # Policy D: only take best candidate if its strictly prior settled history (n>=15) has E[R] > 0
                eligible_d = []
                for rec in (long_cands + short_cands):
                    hist = prior_hist.get(rec[2], [])
                    if len(hist) >= 15 and float(np.mean(hist)) > 0.0:
                        eligible_d.append((float(np.mean(hist)), rec))
                if eligible_d:
                    best_d = max(eligible_d, key=lambda x: x[0])[1]
                    sel_1x["D_causal_prior_exp_positive"].append(best_d[3])
                    sel_2x["D_causal_prior_exp_positive"].append(best_d[4])

    out = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "version": SELECTOR_VERSION,
        "ohlcv_strategies_evaluated": [sid for sid, _ in ohlcv_strats],
        "feed_dependent_marked_insufficient": insufficient_data_counts,
        "by_strategy_direction_1x": {k: _stats(v) for k, v in sorted(by_strat_dir_1x.items())},
        "by_strategy_direction_2x": {k: _stats(v) for k, v in sorted(by_strat_dir_2x.items())},
        "selector_benchmark_1x": {k: _stats(v) for k, v in sel_1x.items()},
        "selector_benchmark_2x": {k: _stats(v) for k, v in sel_2x.items()},
    }
    Path(r"E:\AI tool for tr\scratch\phase07_strategy_research.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(run_phase07_research(), indent=2))

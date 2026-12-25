"""Phase 09 — Real DuckDB Smart Entry, False Breakout & Conservative Limit Fill Ablation.

Compares matched 20-bar breakout/breakdown events on unlocked DuckDB backup (`430,423` candles):
- A_raw_breakout_market
- B_confirmed_strength_only (displacement + body + RVOL + wick)
- C_plus_anti_chase_guard (EMA21 extension <= 2.2 ATR)
- D_conservative_limit_retest (limit at boundary, 2 bps penetration, 6-bar validity)
Also tracks structural bull/bear trap confirmation rates and filter opportunity cost.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.crypto_futures.causal_pattern_engine import _atr_array
from app.crypto_futures.directional_ml_engine import label_triple_barrier_economic
from app.crypto_futures.research_19_1 import _load_candles_duckdb
from app.crypto_futures.smart_entry_engine import (
    SMART_ENTRY_VERSION,
    check_price_extension,
    evaluate_breakout_context,
    simulate_conservative_limit_fill,
)

DUCKDB_BACKUP = Path(r"E:\AI tool for tr\data\backups\pre_phase20_1_20261223_202003\research.duckdb")
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT")
TIMEFRAMES = ("H1", "H4")
MAX_HOLD = 36
SL_ATR = 1.5
TP_R = 2.0


def _stats(rs: list[float], maes: list[float]) -> dict[str, Any]:
    if not rs:
        return {"n": 0, "w": 0, "l": 0, "flat": 0, "wr_pct": 0.0, "exp_r": 0.0, "pf": 0.0, "total_r": 0.0, "max_dd_r": 0.0, "mean_mae_r": 0.0}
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
    return {
        "n": int(a.size),
        "w": w,
        "l": l,
        "flat": fl,
        "wr_pct": round(w / max(w + l, 1) * 100.0, 2),
        "exp_r": round(float(np.mean(a)), 4),
        "pf": round(gw / gl, 3) if gl > 0 else (99.0 if gw > 0 else 0.0),
        "total_r": round(float(np.sum(a)), 2),
        "max_dd_r": round(mdd, 2),
        "mean_mae_r": round(float(np.mean(maes)), 3) if maes else 0.0,
    }


def run_phase09_research() -> dict[str, Any]:
    b1: dict[str, list[float]] = {k: [] for k in ("A_raw_breakout_market", "B_confirmed_strength_only", "C_plus_anti_chase_guard", "D_conservative_limit_retest")}
    b2: dict[str, list[float]] = {k: [] for k in b1}
    maes: dict[str, list[float]] = {k: [] for k in b1}
    long_1x: dict[str, list[float]] = {k: [] for k in b1}
    short_1x: dict[str, list[float]] = {k: [] for k in b1}

    lim_attempts = 0
    lim_filled = 0
    wins_prevented_b = 0
    losses_prevented_b = 0
    structural_fail_next3 = 0
    total_breakouts = 0

    for sym in SYMBOLS:
        for tf in TIMEFRAMES:
            candles = _load_candles_duckdb(DUCKDB_BACKUP, sym, tf)
            if len(candles) < 300:
                continue
            opens = np.array([float(c.open) for c in candles], dtype=np.float64)
            highs = np.array([float(c.high) for c in candles], dtype=np.float64)
            lows = np.array([float(c.low) for c in candles], dtype=np.float64)
            closes = np.array([float(c.close) for c in candles], dtype=np.float64)
            vols = np.array([float(c.volume) for c in candles], dtype=np.float64)
            atr = _atr_array(highs, lows, closes, 14)

            n = len(closes)
            i = 45
            while i < n - MAX_HOLD - 8:
                atr_i = float(atr[i]) if np.isfinite(atr[i]) else 0.0
                if atr_i <= 0:
                    i += 1
                    continue
                bo = evaluate_breakout_context(
                    opens[i - 40 : i + 1], highs[i - 40 : i + 1], lows[i - 40 : i + 1], closes[i - 40 : i + 1], vols[i - 40 : i + 1]
                )
                if bo["state"] not in ("CONFIRMED_BREAKOUT", "WEAK_BREAKOUT_RISK", "CONFIRMED_BREAKDOWN", "WEAK_BREAKDOWN_RISK"):
                    i += 1
                    continue
                direction = bo["direction"]
                boundary = float(bo["boundary"])
                total_breakouts += 1

                # Post-hoc structural failure check (evaluation ONLY — never used as feature!)
                if (direction == "LONG" and np.any(closes[i + 1 : i + 4] < boundary)) or (direction == "SHORT" and np.any(closes[i + 1 : i + 4] > boundary)):
                    structural_fail_next3 += 1

                entry_px = float(opens[i + 1])
                risk = atr_i * SL_ATR
                sl_px = entry_px - risk if direction == "LONG" else entry_px + risk
                tp_px = entry_px + risk * TP_R if direction == "LONG" else entry_px - risk * TP_R
                l1 = label_triple_barrier_economic(
                    direction=direction, entry_price=entry_px, sl_price=sl_px, tp_price=tp_px,
                    highs=highs, lows=lows, closes=closes, start_idx=i + 1,
                    max_hold_bars=MAX_HOLD, cost_bps_round_trip=15.0,
                )
                if l1.get("status") != "RESOLVED":
                    i += 1
                    continue
                r1 = float(l1["net_r"])
                r2 = r1 - (15.0 / ((risk / entry_px) * 10_000.0))
                mae_r = float(l1["mae_r"])
                b1["A_raw_breakout_market"].append(r1)
                b2["A_raw_breakout_market"].append(r2)
                maes["A_raw_breakout_market"].append(mae_r)
                (long_1x if direction == "LONG" else short_1x)["A_raw_breakout_market"].append(r1)

                is_conf = bo["state"] in ("CONFIRMED_BREAKOUT", "CONFIRMED_BREAKDOWN")
                if is_conf:
                    b1["B_confirmed_strength_only"].append(r1)
                    b2["B_confirmed_strength_only"].append(r2)
                    maes["B_confirmed_strength_only"].append(mae_r)
                    (long_1x if direction == "LONG" else short_1x)["B_confirmed_strength_only"].append(r1)
                    ext = check_price_extension(closes[i - 40 : i + 1], highs[i - 40 : i + 1], lows[i - 40 : i + 1], direction=direction)
                    if ext["state"] == "OK":
                        b1["C_plus_anti_chase_guard"].append(r1)
                        b2["C_plus_anti_chase_guard"].append(r2)
                        maes["C_plus_anti_chase_guard"].append(mae_r)
                        (long_1x if direction == "LONG" else short_1x)["C_plus_anti_chase_guard"].append(r1)
                else:
                    if l1["economic_outcome"] == "WIN":
                        wins_prevented_b += 1
                    elif l1["economic_outcome"] == "LOSS":
                        losses_prevented_b += 1

                # Conservative limit retest at broken boundary
                lim_attempts += 1
                fill = simulate_conservative_limit_fill(
                    direction=direction, limit_price=boundary, highs=highs, lows=lows,
                    start_idx=i + 1, validity_bars=6, min_penetration_bps=2.0,
                )
                if fill["status"] == "SHADOW_FILLED":
                    lim_filled += 1
                    f_idx = int(fill["fill_idx"])
                    f_px = float(fill["fill_price"])
                    sl_l = f_px - risk if direction == "LONG" else f_px + risk
                    tp_l = f_px + risk * TP_R if direction == "LONG" else f_px - risk * TP_R
                    ll = label_triple_barrier_economic(
                        direction=direction, entry_price=f_px, sl_price=sl_l, tp_price=tp_l,
                        highs=highs, lows=lows, closes=closes, start_idx=f_idx,
                        max_hold_bars=MAX_HOLD, cost_bps_round_trip=15.0,
                    )
                    if ll.get("status") == "RESOLVED":
                        rl1 = float(ll["net_r"])
                        rl2 = rl1 - (15.0 / ((risk / f_px) * 10_000.0))
                        b1["D_conservative_limit_retest"].append(rl1)
                        b2["D_conservative_limit_retest"].append(rl2)
                        maes["D_conservative_limit_retest"].append(float(ll["mae_r"]))
                        (long_1x if direction == "LONG" else short_1x)["D_conservative_limit_retest"].append(rl1)

                i = max(i + 4, int(l1["exit_idx"]) + 1)

    fill_rate = lim_filled / max(lim_attempts, 1)
    d_cond_r = float(np.mean(b1["D_conservative_limit_retest"])) if b1["D_conservative_limit_retest"] else 0.0
    out = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "version": SMART_ENTRY_VERSION,
        "total_breakout_events": total_breakouts,
        "structural_fail_within_3bars_pct": round(structural_fail_next3 / max(total_breakouts, 1) * 100.0, 2),
        "filter_B_opportunity_cost": {
            "wins_prevented": wins_prevented_b,
            "losses_prevented": losses_prevented_b,
        },
        "limit_retest_fill_stats": {
            "attempts": lim_attempts,
            "filled": lim_filled,
            "fill_rate_pct": round(fill_rate * 100.0, 2),
            "exp_r_per_filled_trade_1x": round(d_cond_r, 4),
            "exp_r_per_original_candidate_1x": round(d_cond_r * fill_rate, 4),
        },
        "ablation_1x": {k: _stats(b1[k], maes[k]) for k in b1},
        "ablation_2x": {k: _stats(b2[k], maes[k]) for k in b2},
        "long_1x": {k: _stats(long_1x[k], []) for k in long_1x},
        "short_1x": {k: _stats(short_1x[k], []) for k in short_1x},
    }
    Path(r"E:\AI tool for tr\scratch\phase09_entry_research.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(run_phase09_research(), indent=2))

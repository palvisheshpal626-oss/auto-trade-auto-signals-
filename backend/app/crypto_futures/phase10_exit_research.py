"""Phase 10 — Real DuckDB Dynamic Exit, Stop-Width Ablation & Block-Bootstrap Monte Carlo."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.crypto_futures.causal_pattern_engine import _atr_array
from app.crypto_futures.intelligent_exit_engine import (
    EXIT_ENGINE_VERSION,
    monte_carlo_block_bootstrap,
    simulate_dynamic_exit_path,
)
from app.crypto_futures.research_19_1 import _load_candles_duckdb

DUCKDB_BACKUP = Path(r"E:\AI tool for tr\data\backups\pre_phase20_1_20261223_202003\research.duckdb")
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT")
TIMEFRAMES = ("H1", "H4")
MAX_HOLD = 36


def _stats(rs: list[float], gbs: list[float] | None = None) -> dict[str, Any]:
    if not rs:
        return {"n": 0, "w": 0, "l": 0, "wr_pct": 0.0, "exp_r": 0.0, "pf": 0.0, "total_r": 0.0, "max_dd_r": 0.0, "mean_giveback_r": 0.0}
    a = np.asarray(rs, dtype=np.float64)
    w = int(np.sum(a > 0.05))
    l = int(np.sum(a < -0.05))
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
        "wr_pct": round(w / max(w + l, 1) * 100.0, 2),
        "exp_r": round(float(np.mean(a)), 4),
        "pf": round(gw / gl, 3) if gl > 0 else (99.0 if gw > 0 else 0.0),
        "total_r": round(float(np.sum(a)), 2),
        "max_dd_r": round(mdd, 2),
        "mean_giveback_r": round(float(np.mean(gbs)), 3) if gbs else 0.0,
    }


def run_phase10_research() -> dict[str, Any]:
    policies = ("FIXED_SL_TP", "BREAK_EVEN_1R", "ATR_TRAILING", "PARTIAL_50_50_BE")
    p1: dict[str, list[float]] = {p: [] for p in policies}
    p2: dict[str, list[float]] = {p: [] for p in policies}
    pgb: dict[str, list[float]] = {p: [] for p in policies}
    sl_mults = (1.0, 1.5, 2.0, 2.5)
    sl_res_1x: dict[str, list[float]] = {f"ATR_{m:.1f}x": [] for m in sl_mults}
    sl_res_2x: dict[str, list[float]] = {f"ATR_{m:.1f}x": [] for m in sl_mults}

    for sym in SYMBOLS:
        for tf in TIMEFRAMES:
            candles = _load_candles_duckdb(DUCKDB_BACKUP, sym, tf)
            if len(candles) < 300:
                continue
            opens = np.array([float(c.open) for c in candles], dtype=np.float64)
            highs = np.array([float(c.high) for c in candles], dtype=np.float64)
            lows = np.array([float(c.low) for c in candles], dtype=np.float64)
            closes = np.array([float(c.close) for c in candles], dtype=np.float64)
            atr = _atr_array(highs, lows, closes, 14)
            n = len(closes)

            i = 45
            while i < n - MAX_HOLD - 4:
                atr_i = float(atr[i]) if np.isfinite(atr[i]) else 0.0
                if atr_i <= 0:
                    i += 1
                    continue
                hi20 = float(np.max(highs[i - 20 : i]))
                lo20 = float(np.min(lows[i - 20 : i]))
                direction = "LONG" if closes[i] > hi20 else ("SHORT" if closes[i] < lo20 else None)
                if direction is None:
                    i += 1
                    continue
                entry_px = float(opens[i + 1])
                sign = 1.0 if direction == "LONG" else -1.0
                sl_15 = entry_px - sign * max(atr_i * 1.5, entry_px * 0.0025)

                last_exit = i + 4
                for pol in policies:
                    tp1_r = 1.85 if pol == "PARTIAL_50_50_BE" else 2.0
                    s1 = simulate_dynamic_exit_path(
                        direction=direction, entry_price=entry_px, initial_stop=sl_15,
                        tp1_r=tp1_r, tp2_r=3.0, highs=highs, lows=lows, closes=closes,
                        atr_series=atr, start_idx=i + 1, max_hold_bars=MAX_HOLD,
                        policy=pol, cost_bps_round_trip=15.0,
                    )
                    if s1.get("status") == "RESOLVED":
                        p1[pol].append(float(s1["net_r"]))
                        p2[pol].append(float(s1["net_r"]) - float(s1["cost_r"]))
                        pgb[pol].append(float(s1["giveback_r"]))
                        if pol == "FIXED_SL_TP":
                            last_exit = max(last_exit, int(s1["exit_idx"]) + 1)

                for m in sl_mults:
                    sl_m = entry_px - sign * max(atr_i * m, entry_px * 0.0025)
                    sm = simulate_dynamic_exit_path(
                        direction=direction, entry_price=entry_px, initial_stop=sl_m,
                        tp1_r=2.0, tp2_r=3.0, highs=highs, lows=lows, closes=closes,
                        atr_series=atr, start_idx=i + 1, max_hold_bars=MAX_HOLD,
                        policy="FIXED_SL_TP", cost_bps_round_trip=15.0,
                    )
                    if sm.get("status") == "RESOLVED":
                        sl_res_1x[f"ATR_{m:.1f}x"].append(float(sm["net_r"]))
                        sl_res_2x[f"ATR_{m:.1f}x"].append(float(sm["net_r"]) - float(sm["cost_r"]))

                i = max(i + 4, last_exit)

    out = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "version": EXIT_ENGINE_VERSION,
        "dynamic_exit_ablation_1x": {p: _stats(p1[p], pgb[p]) for p in policies},
        "dynamic_exit_ablation_2x": {p: _stats(p2[p], pgb[p]) for p in policies},
        "sl_multiplier_ablation_1x": {k: _stats(v) for k, v in sl_res_1x.items()},
        "sl_multiplier_ablation_2x": {k: _stats(v) for k, v in sl_res_2x.items()},
        "monte_carlo_fixed_1x": monte_carlo_block_bootstrap(p1["FIXED_SL_TP"], n_sims=500, block_size=10, seed=42),
        "monte_carlo_partial_1x": monte_carlo_block_bootstrap(p1["PARTIAL_50_50_BE"], n_sims=500, block_size=10, seed=42),
    }
    Path(r"E:\AI tool for tr\scratch\phase10_exit_research.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(run_phase10_research(), indent=2))

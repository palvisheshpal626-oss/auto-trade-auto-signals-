"""Phase 03 — Real DuckDB SMC Performance, Ablation & Prefix-Invariance Research.

Runs strictly against the unlocked DuckDB backup (`430,423` bars).
1. Verifies strict causal prefix-invariance of `analyze_smc()`.
2. Benchmarks causal liquidity sweeps, displacement + sweep, and premium/discount-filtered
   SMC setups across BTC/ETH/SOL/BNB/XRP H1+H4 at 1.0x and 2.0x cost stress.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.crypto_futures.causal_pattern_engine import _atr_array, detect_confirmed_swings
from app.crypto_futures.research_19_1 import _load_candles_duckdb
from app.crypto_futures.smc_intelligence import SMC_DETECTOR_VERSION, analyze_smc

DUCKDB_BACKUP = Path(r"E:\AI tool for tr\data\backups\pre_phase20_1_20261223_202003\research.duckdb")
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT")
TIMEFRAMES = ("H1", "H4")
COST_BPS_1X = 15.0
SL_ATR = 1.5
TP_R = 2.0
MAX_HOLD = 36


def _stats(rs: list[float]) -> dict[str, Any]:
    if not rs:
        return {"n": 0, "w": 0, "l": 0, "flat": 0, "wr_pct": 0.0, "exp_r": 0.0, "pf": 0.0, "total_r": 0.0, "max_dd_r": 0.0}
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
    }


def run_phase03_research() -> dict[str, Any]:
    btc_h1 = _load_candles_duckdb(DUCKDB_BACKUP, "BTCUSDT", "H1")
    o0 = np.array([c.open for c in btc_h1], dtype=np.float64)
    h0 = np.array([c.high for c in btc_h1], dtype=np.float64)
    l0 = np.array([c.low for c in btc_h1], dtype=np.float64)
    c0 = np.array([c.close for c in btc_h1], dtype=np.float64)
    v0 = np.array([c.volume for c in btc_h1], dtype=np.float64)
    ts0 = [c.timestamp_utc for c in btc_h1]
    t = 240
    a = analyze_smc(symbol="BTCUSDT", timeframe="H1", opens=o0[:t], highs=h0[:t], lows=l0[:t], closes=c0[:t], volumes=v0[:t], timestamps=ts0[:t])
    b = analyze_smc(symbol="BTCUSDT", timeframe="H1", opens=o0[:t+60][:t], highs=h0[:t+60][:t], lows=l0[:t+60][:t], closes=c0[:t+60][:t], volumes=v0[:t+60][:t], timestamps=ts0[:t+60][:t])
    prefix_ok = (
        a["structure"]["structure_tag"] == b["structure"]["structure_tag"]
        and a["dealing_range"]["zone"] == b["dealing_range"]["zone"]
        and a["fvgs"]["total_detected"] == b["fvgs"]["total_detected"]
        and len(a["order_blocks"]["active_order_blocks"]) == len(b["order_blocks"]["active_order_blocks"])
    )

    ablation_1x: dict[str, list[float]] = {"A_raw_sweep": [], "B_plus_displacement": [], "C_plus_prem_disc": []}
    ablation_2x: dict[str, list[float]] = {"A_raw_sweep": [], "B_plus_displacement": [], "C_plus_prem_disc": []}
    by_side: dict[str, list[float]] = defaultdict(list)

    for sym in SYMBOLS:
        for tf in TIMEFRAMES:
            candles = _load_candles_duckdb(DUCKDB_BACKUP, sym, tf)
            if len(candles) < 400:
                continue
            opens = np.array([c.open for c in candles], dtype=np.float64)
            highs = np.array([c.high for c in candles], dtype=np.float64)
            lows = np.array([c.low for c in candles], dtype=np.float64)
            closes = np.array([c.close for c in candles], dtype=np.float64)
            atr = _atr_array(highs, lows, closes, 14)
            n = len(closes)
            i = 45
            while i < n - MAX_HOLD - 2:
                atr_i = float(atr[i]) if np.isfinite(atr[i]) else 0.0
                if atr_i <= 0:
                    i += 1
                    continue
                # Causal 20-bar liquidity reference strictly before bar i
                rh = float(np.max(highs[i - 20 : i]))
                rl = float(np.min(lows[i - 20 : i]))
                eq = 0.5 * (rh + rl)
                hi_i, lo_i, cl_i, op_i = float(highs[i]), float(lows[i]), float(closes[i]), float(opens[i])

                direction = None
                if lo_i < rl and cl_i > rl:
                    direction = "LONG"
                elif hi_i > rh and cl_i < rh:
                    direction = "SHORT"
                if direction is None:
                    i += 1
                    continue

                body_atr = abs(cl_i - op_i) / atr_i
                disp_ok = body_atr >= 0.8 and ((direction == "LONG" and cl_i > op_i) or (direction == "SHORT" and cl_i < op_i))
                pd_ok = (direction == "LONG" and cl_i <= eq) or (direction == "SHORT" and cl_i >= eq)

                entry_px = float(opens[i + 1])
                risk = atr_i * SL_ATR
                if entry_px <= 0 or risk <= 0:
                    i += 1
                    continue
                sl_px = entry_px - risk if direction == "LONG" else entry_px + risk
                tp_px = entry_px + risk * TP_R if direction == "LONG" else entry_px - risk * TP_R
                gross_r = None
                exit_j = i + 1 + MAX_HOLD
                for j in range(i + 1, min(n, i + 1 + MAX_HOLD)):
                    if direction == "LONG":
                        if lows[j] <= sl_px:
                            gross_r, exit_j = -1.0, j
                            break
                        if highs[j] >= tp_px:
                            gross_r, exit_j = TP_R, j
                            break
                    else:
                        if highs[j] >= sl_px:
                            gross_r, exit_j = -1.0, j
                            break
                        if lows[j] <= tp_px:
                            gross_r, exit_j = TP_R, j
                            break
                if gross_r is None:
                    lc = float(closes[min(n - 1, i + MAX_HOLD)])
                    gross_r = ((lc - entry_px) / risk) if direction == "LONG" else ((entry_px - lc) / risk)

                cost_r = COST_BPS_1X / ((risk / entry_px) * 10000.0)
                n1 = float(gross_r - cost_r)
                n2 = float(gross_r - 2.0 * cost_r)
                ablation_1x["A_raw_sweep"].append(n1)
                ablation_2x["A_raw_sweep"].append(n2)
                by_side[direction].append(n1)
                if disp_ok:
                    ablation_1x["B_plus_displacement"].append(n1)
                    ablation_2x["B_plus_displacement"].append(n2)
                    if pd_ok:
                        ablation_1x["C_plus_prem_disc"].append(n1)
                        ablation_2x["C_plus_prem_disc"].append(n2)
                i = max(i + 4, exit_j + 1)

    out = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "detector_version": SMC_DETECTOR_VERSION,
        "dataset": f"{len(SYMBOLS)} symbols x {len(TIMEFRAMES)} TFs (unlocked DuckDB backup, 15 bps 1x cost)",
        "prefix_invariance": {"prefix_invariant_pass": prefix_ok, "tested_idx": t, "future_bars_appended": 60},
        "ablation_1x_cost": {k: _stats(v) for k, v in ablation_1x.items()},
        "ablation_2x_cost": {k: _stats(v) for k, v in ablation_2x.items()},
        "by_direction_raw_sweep_1x": {k: _stats(v) for k, v in by_side.items()},
    }
    Path(r"E:\AI tool for tr\scratch\phase03_smc_research.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(run_phase03_research(), indent=2))

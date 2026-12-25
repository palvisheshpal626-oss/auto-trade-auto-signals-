"""Phase 05 — Real DuckDB Order-Flow (Taker Buy/Sell Delta) & Derivatives Ablation Research.

Uses strictly the unlocked DuckDB backup (`430,423` candles, `17,316` funding,
`12,628` OI, `4,277` liquidations).
Compares matched H1/H4 breakout events:
- A_baseline_raw
- B_plus_taker_delta_confirm (genuine Binance taker_buy_base_volume!)
- C_plus_funding_non_extreme (strictly causal as-of funding history!)
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np

from app.crypto_futures.causal_pattern_engine import _atr_array
from app.crypto_futures.orderflow_intelligence import ORDERFLOW_VERSION
from app.crypto_futures.research_19_1 import _load_candles_duckdb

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
        "n": int(a.size), "w": w, "l": l, "flat": fl,
        "wr_pct": round(w / max(w + l, 1) * 100.0, 2),
        "exp_r": round(float(np.mean(a)), 4),
        "pf": round(gw / gl, 3) if gl > 0 else (99.0 if gw > 0 else 0.0),
        "total_r": round(float(np.sum(a)), 2),
        "max_dd_r": round(mdd, 2),
    }


def run_phase05_research() -> dict[str, Any]:
    con = duckdb.connect(str(DUCKDB_BACKUP), read_only=True)
    counts = {}
    for t in ("cf_candles", "cf_funding_history", "cf_oi_history", "cf_liquidations"):
        counts[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    fund_df = con.execute("SELECT symbol, funding_time_ms, funding_rate FROM cf_funding_history ORDER BY funding_time_ms ASC").fetchdf()
    con.close()

    fund_by_sym: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for sym, grp in fund_df.groupby("symbol"):
        fund_by_sym[str(sym)] = (grp["funding_time_ms"].to_numpy(dtype=np.int64), grp["funding_rate"].to_numpy(dtype=np.float64))

    b1 = {"A_baseline_raw": [], "B_plus_taker_delta": [], "C_plus_funding_gate": []}
    b2 = {k: [] for k in b1}
    as_of_ok = True

    for sym in SYMBOLS:
        f_pair = fund_by_sym.get(sym)
        for tf in TIMEFRAMES:
            candles = _load_candles_duckdb(DUCKDB_BACKUP, sym, tf)
            if len(candles) < 300:
                continue
            opens = np.array([c.open for c in candles], dtype=np.float64)
            highs = np.array([c.high for c in candles], dtype=np.float64)
            lows = np.array([c.low for c in candles], dtype=np.float64)
            closes = np.array([c.close for c in candles], dtype=np.float64)
            vols = np.array([c.volume for c in candles], dtype=np.float64)
            tb_vols = np.array([c.taker_buy_base_volume for c in candles], dtype=np.float64)
            c_ms = np.array([int(c.close_time_ms) for c in candles], dtype=np.int64)
            atr = _atr_array(highs, lows, closes, 14)

            n = len(closes)
            i = 40
            while i < n - MAX_HOLD - 2:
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

                v_i = float(vols[i])
                tb_i = float(tb_vols[i])
                buy_ratio = (tb_i / v_i) if v_i > 1e-12 else 0.5
                delta_ok = (direction == "LONG" and buy_ratio >= 0.54) or (direction == "SHORT" and buy_ratio <= 0.46)

                fund_ok = True
                if f_pair is not None:
                    f_ts, f_rt = f_pair
                    idx = int(np.searchsorted(f_ts, int(c_ms[i]), side="right")) - 1
                    if idx >= 0:
                        if int(f_ts[idx]) > int(c_ms[i]):
                            as_of_ok = False
                        fr_bps = float(f_rt[idx]) * 10_000.0
                        # Reject extreme crowded funding (> +5 bps for LONG, < -5 bps for SHORT)
                        if (direction == "LONG" and fr_bps > 5.0) or (direction == "SHORT" and fr_bps < -5.0):
                            fund_ok = False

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
                cost_r = COST_BPS_1X / ((risk / entry_px) * 10_000.0)
                n1 = float(gross_r - cost_r)
                n2 = float(gross_r - 2.0 * cost_r)

                b1["A_baseline_raw"].append(n1)
                b2["A_baseline_raw"].append(n2)
                if delta_ok:
                    b1["B_plus_taker_delta"].append(n1)
                    b2["B_plus_taker_delta"].append(n2)
                    if fund_ok:
                        b1["C_plus_funding_gate"].append(n1)
                        b2["C_plus_funding_gate"].append(n2)
                i = max(i + 4, exit_j + 1)

    out = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "version": ORDERFLOW_VERSION,
        "duckdb_counts": counts,
        "as_of_funding_leakage_free": as_of_ok,
        "ablation_1x_cost": {k: _stats(v) for k, v in b1.items()},
        "ablation_2x_cost": {k: _stats(v) for k, v in b2.items()},
    }
    Path(r"E:\AI tool for tr\scratch\phase05_orderflow_research.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(run_phase05_research(), indent=2))

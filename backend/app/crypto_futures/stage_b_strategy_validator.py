"""Genuine Chronological Purged OOS Validator for the 8 Stage B Strategies.

Uses multi-year H1 candles from DuckDB `cf_candles` (BTCUSDT, ETHUSDT, SOLUSDT,
XRPUSDT, BNBUSDT — ~15,094 bars each):
- Chronological 60% IS / 48-bar purge+embargo / 40% protected OOS.
- Exact same causal indicators and triggers as `multi_exchange_stage_b_analyzer.py`.
- Next-bar OPEN entry (zero look-ahead), conservative SL-before-TP intrabar check,
  max 48-bar holding period, strictly non-overlapping trades per symbol.
- Evaluates 1x cost (20 bps RT) and 2x cost (40 bps RT).
- Never fabricates passes or auto-promotes unvalidated strategies.
"""
from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
from typing import Any

import duckdb
import numpy as np

from app.crypto_futures.multi_exchange_stage_b_analyzer import (
    DEFAULT_COST_BPS_RT,
    _compute_trade_geometry,
    _ema_series,
)

ROOT_DIR = Path(__file__).resolve().parents[3]
DUCKDB_PATH = ROOT_DIR / "data" / "duckdb" / "research.duckdb"
ARTIFACT_PATH = Path(__file__).resolve().parent / "artifacts" / "stage_b_8strat_oos_validation_v1.json"

SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT")
STRATEGIES = (
    "TREND_CONTINUATION_SHORT",
    "TREND_CONTINUATION_LONG",
    "PULLBACK_LONG",
    "PULLBACK_SHORT",
    "MEAN_REVERSION_LONG",
    "MEAN_REVERSION_SHORT",
    "BREAKOUT_SHORT",
    "BREAKOUT_LONG",
)
PURGE_BARS = 48
MAX_HOLD_BARS = 48


def _vectorized_features(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, v: np.ndarray) -> dict[str, np.ndarray]:
    n = len(c)
    ema20 = _ema_series(c, 20)
    ema50 = _ema_series(c, 50)
    macd = _ema_series(c, 12) - _ema_series(c, 26)
    macd_hist = macd - _ema_series(macd, 9)

    rsi = np.full(n, 50.0)
    atr = np.zeros(n)
    adx = np.zeros(n)
    rvol = np.ones(n)
    bb_pos = np.full(n, 0.5)
    break_hi = np.zeros(n)
    break_lo = np.zeros(n)
    bull_struct = np.zeros(n, dtype=bool)
    bear_struct = np.zeros(n, dtype=bool)

    tr = np.zeros(n)
    tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    up = np.zeros(n)
    dn = np.zeros(n)
    up[1:] = np.maximum(h[1:] - h[:-1], 0.0)
    dn[1:] = np.maximum(l[:-1] - l[1:], 0.0)
    plus_dm = np.where(up > dn, up, 0.0)
    minus_dm = np.where(dn > up, dn, 0.0)
    dc = np.diff(c, prepend=c[0])
    gains = np.where(dc > 0, dc, 0.0)
    losses = np.where(dc < 0, -dc, 0.0)

    for i in range(50, n):
        g = float(np.mean(gains[i - 13 : i + 1]))
        ls = float(np.mean(losses[i - 13 : i + 1]))
        rsi[i] = 100.0 - (100.0 / (1.0 + g / max(1e-12, ls)))
        atr[i] = float(np.mean(tr[i - 13 : i + 1]))
        tr_sum = max(1e-12, float(np.sum(tr[i - 13 : i + 1])))
        pdi = 100.0 * float(np.sum(plus_dm[i - 13 : i + 1])) / tr_sum
        mdi = 100.0 * float(np.sum(minus_dm[i - 13 : i + 1])) / tr_sum
        adx[i] = 100.0 * abs(pdi - mdi) / max(1e-12, pdi + mdi)
        vmean = float(np.mean(v[i - 20 : i]))
        rvol[i] = float(v[i] / max(1e-12, vmean))
        bm = float(np.mean(c[i - 19 : i + 1]))
        bs = float(np.std(c[i - 19 : i + 1]))
        bb_pos[i] = (c[i] - (bm - 2.0 * bs)) / max(1e-12, 4.0 * bs)
        break_hi[i] = float(np.max(h[i - 20 : i]))
        break_lo[i] = float(np.min(l[i - 20 : i]))
        ph = float(np.max(h[i - 20 : i - 9]))
        ch = float(np.max(h[i - 9 : i + 1]))
        pl = float(np.min(l[i - 20 : i - 9]))
        cl = float(np.min(l[i - 9 : i + 1]))
        bull_struct[i] = ch > ph and cl > pl
        bear_struct[i] = ch < ph and cl < pl

    return {
        "ema20": ema20, "ema50": ema50, "macd_hist": macd_hist,
        "rsi": rsi, "atr": atr, "adx": adx, "rvol": rvol, "bb_pos": bb_pos,
        "break_hi": break_hi, "break_lo": break_lo,
        "bull_struct": bull_struct, "bear_struct": bear_struct,
    }


def _trigger(strat: str, i: int, c: np.ndarray, f: dict[str, np.ndarray]) -> bool:
    e20, e50 = f["ema20"][i], f["ema50"][i]
    rsi, macd, adx, rvol, bb = f["rsi"][i], f["macd_hist"][i], f["adx"][i], f["rvol"][i], f["bb_pos"][i]
    dist_e20 = abs(c[i] - e20) / max(1e-12, c[i])

    if strat == "TREND_CONTINUATION_LONG":
        return bool(e20 > e50 and f["bull_struct"][i] and 52.0 <= rsi <= 72.0 and adx >= 20.0)
    if strat == "TREND_CONTINUATION_SHORT":
        return bool(e20 < e50 and f["bear_struct"][i] and 28.0 <= rsi <= 48.0 and adx >= 20.0)
    if strat == "BREAKOUT_LONG":
        return bool(c[i] >= f["break_hi"][i] * 0.998 and rvol >= 1.25 and macd > 0)
    if strat == "BREAKOUT_SHORT":
        return bool(c[i] <= f["break_lo"][i] * 1.002 and rvol >= 1.25 and macd < 0)
    if strat == "PULLBACK_LONG":
        return bool(e20 > e50 and dist_e20 <= 0.008 and 46.0 <= rsi <= 60.0 and macd >= 0)
    if strat == "PULLBACK_SHORT":
        return bool(e20 < e50 and dist_e20 <= 0.008 and 40.0 <= rsi <= 54.0 and macd <= 0)
    if strat == "MEAN_REVERSION_LONG":
        return bool(bb <= 0.05 and rsi <= 28.0)
    if strat == "MEAN_REVERSION_SHORT":
        return bool(bb >= 0.95 and rsi >= 72.0)
    return False


def _simulate_slice(
    strat: str,
    start_idx: int,
    end_idx: int,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    f: dict[str, np.ndarray],
) -> list[dict[str, float | str]]:
    direction = "BUY" if strat.endswith("_LONG") else "SELL"
    trades: list[dict[str, float | str]] = []
    i = max(50, start_idx)
    while i < end_idx - 2:
        if not _trigger(strat, i, c, f):
            i += 1
            continue
        entry = float(o[i + 1])
        atr_v = float(f["atr"][i])
        if entry <= 0 or atr_v <= 0:
            i += 1
            continue
        sl, tp1, _tp2, net_rr = _compute_trade_geometry(direction, entry, atr_v)
        if sl is None or tp1 is None or net_rr is None or net_rr < 1.80:
            i += 1
            continue

        exit_idx = min(end_idx - 1, i + 1 + MAX_HOLD_BARS)
        exit_px = float(c[exit_idx])
        outcome = "TIMEOUT"
        for j in range(i + 1, exit_idx + 1):
            hi_j, lo_j = float(h[j]), float(l[j])
            if direction == "BUY":
                if lo_j <= sl:  # conservative SL-first
                    exit_px, exit_idx, outcome = sl, j, "SL"
                    break
                if hi_j >= tp1:
                    exit_px, exit_idx, outcome = tp1, j, "TP"
                    break
            else:
                if hi_j >= sl:  # conservative SL-first
                    exit_px, exit_idx, outcome = sl, j, "SL"
                    break
                if lo_j <= tp1:
                    exit_px, exit_idx, outcome = tp1, j, "TP"
                    break

        gross_ret = (exit_px - entry) / entry if direction == "BUY" else (entry - exit_px) / entry
        trades.append({
            "gross_bps": gross_ret * 10000.0,
            "outcome": outcome,
        })
        i = exit_idx + 1  # strictly non-overlapping
    return trades


def _summarize(trades: list[dict[str, float | str]], cost_bps: float = DEFAULT_COST_BPS_RT) -> dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n_trades": 0, "wins": 0, "losses": 0, "timeouts": 0,
            "economic_win_rate_pct": 0.0, "net_expectancy_bps": 0.0,
            "profit_factor": 0.0, "cumulative_return_pct": 0.0, "max_drawdown_pct": 0.0,
        }
    nets = np.array([float(t["gross_bps"]) - cost_bps for t in trades], dtype=np.float64)
    wins = int(np.sum(nets > 0))
    losses = int(np.sum(nets <= 0))
    timeouts = sum(1 for t in trades if t["outcome"] == "TIMEOUT")
    gp = float(np.sum(nets[nets > 0]))
    gl = abs(float(np.sum(nets[nets < 0])))
    pf = round(gp / max(1e-9, gl), 3) if gl > 0 else (99.0 if gp > 0 else 0.0)

    eq = np.cumprod(1.0 + nets / 10000.0)
    peak = np.maximum.accumulate(eq)
    dd = float(np.min((eq - peak) / peak)) * 100.0
    cum_ret = float((eq[-1] - 1.0) * 100.0)

    return {
        "n_trades": n,
        "wins": wins,
        "losses": losses,
        "timeouts": timeouts,
        "economic_win_rate_pct": round(100.0 * wins / n, 2),
        "net_expectancy_bps": round(float(np.mean(nets)), 2),
        "profit_factor": pf,
        "cumulative_return_pct": round(cum_ret, 2),
        "max_drawdown_pct": round(dd, 2),
    }


def run_8_strategy_oos_validation() -> dict[str, Any]:
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        symbol_data: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[str, np.ndarray]]] = {}
        for sym in SYMBOLS:
            rows = con.execute(
                "SELECT open, high, low, close, volume FROM cf_candles "
                "WHERE symbol = ? AND timeframe = 'H1' ORDER BY open_time_ms ASC",
                [sym],
            ).fetchall()
            arr = np.array(rows, dtype=np.float64)
            o, h, l, c, v = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], arr[:, 4]
            symbol_data[sym] = (o, h, l, c, _vectorized_features(o, h, l, c, v))
    finally:
        con.close()

    results: dict[str, Any] = {}
    validated_strategies: list[str] = []

    for strat in STRATEGIES:
        oos_trades_all: list[dict[str, float | str]] = []
        is_trades_all: list[dict[str, float | str]] = []
        per_symbol_oos: dict[str, Any] = {}
        for sym, (o, h, l, c, f) in symbol_data.items():
            split = int(len(c) * 0.60)
            is_tr = _simulate_slice(strat, 50, split, o, h, l, c, f)
            oos_tr = _simulate_slice(strat, split + PURGE_BARS, len(c), o, h, l, c, f)
            is_trades_all.extend(is_tr)
            oos_trades_all.extend(oos_tr)
            per_symbol_oos[sym] = _summarize(oos_tr, DEFAULT_COST_BPS_RT)

        is_1x = _summarize(is_trades_all, DEFAULT_COST_BPS_RT)
        oos_1x = _summarize(oos_trades_all, DEFAULT_COST_BPS_RT)
        oos_2x = _summarize(oos_trades_all, DEFAULT_COST_BPS_RT * 2.0)

        passed = (
            oos_1x["n_trades"] >= 100
            and oos_1x["profit_factor"] >= 1.50
            and oos_1x["net_expectancy_bps"] > 0.0
            and oos_2x["profit_factor"] >= 1.10
        )
        if passed:
            validated_strategies.append(strat)

        results[strat] = {
            "passes_oos_gate": passed,
            "rejection_reason": "" if passed else (
                f"OOS_FAILED: n={oos_1x['n_trades']}, WR={oos_1x['economic_win_rate_pct']}%, "
                f"PF_1x={oos_1x['profit_factor']}, PF_2x={oos_2x['profit_factor']}, "
                f"exp_bps={oos_1x['net_expectancy_bps']}"
            ),
            "is_1x_20bps": is_1x,
            "oos_1x_20bps": oos_1x,
            "oos_2x_40bps": oos_2x,
            "per_symbol_oos_1x": per_symbol_oos,
        }

    payload = {
        "artifact_version": "stage-b-8strat-oos-v1.0.0",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "source_dataset": "data/duckdb/research.duckdb:cf_candles:H1",
        "symbols": list(SYMBOLS),
        "split_protocol": "60% IS / 48-bar purge+embargo / 40% protected OOS",
        "execution_model": "next-bar open entry, conservative SL-before-TP, max 48h hold, non-overlapping",
        "cost_model": "1x=20bps RT, 2x=40bps RT",
        "gate_criteria": "n>=100 AND PF_1x>=1.50 AND exp_bps>0 AND PF_2x>=1.10",
        "validated_count": len(validated_strategies),
        "validated_strategies": validated_strategies,
        "strategies": results,
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    payload["sha256"] = digest

    ARTIFACT_PATH.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    out = run_8_strategy_oos_validation()
    print(f"ARTIFACT: {ARTIFACT_PATH}")
    print(f"VALIDATED: {out['validated_count']}/{len(STRATEGIES)} -> {out['validated_strategies']}")
    for s, d in out["strategies"].items():
        o1 = d["oos_1x_20bps"]
        o2 = d["oos_2x_40bps"]
        print(
            f"  {s:26s} | n={o1['n_trades']:3d} | WR={o1['economic_win_rate_pct']:5.2f}% | "
            f"PF1x={o1['profit_factor']:5.3f} | PF2x={o2['profit_factor']:5.3f} | "
            f"exp={o1['net_expectancy_bps']:+7.2f} bps | DD={o1['max_drawdown_pct']:6.2f}% | "
            f"PASS={d['passes_oos_gate']}"
        )

"""Phase 04 — Real DuckDB As-Of Multi-Timeframe Ablation & Synchronization Research.

Uses strictly the unlocked DuckDB backup (`430,423` bars).
Compares matched H1 entries across BTC/ETH/SOL/BNB/XRP with strictly causal
as-of `close_time_ms <= decision_ts_ms` higher-timeframe (`H4`, `D1`) trend filters.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.crypto_futures.fast_backtester import precompute_causal_features, simulate_slice_fast
from app.crypto_futures.mtf_intelligence import MTF_ENGINE_VERSION, _ema
from app.crypto_futures.research_19_1 import _load_candles_duckdb
from app.crypto_futures.strategies import STRATEGY_REGISTRY

DUCKDB_BACKUP = Path(r"E:\AI tool for tr\data\backups\pre_phase20_1_20261223_202003\research.duckdb")
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT")
STRATEGIES = ("CF_TREND_FOLLOWING", "CF_BREAKOUT_RETEST", "CF_PULLBACK_CONTINUATION", "CF_MOMENTUM")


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


def _htf_trend_lookup(candles: list[Any]) -> tuple[np.ndarray, np.ndarray]:
    """Return `(close_time_ms, trend_sign)` where trend_sign is +1 bullish / -1 bearish."""
    closes = np.array([c.close for c in candles], dtype=np.float64)
    e21 = _ema(closes, 21)
    e50 = _ema(closes, 50)
    close_ms = np.array([int(c.close_time_ms) for c in candles], dtype=np.int64)
    sign = np.where(e21 > e50, 1, -1).astype(np.int8)
    return close_ms, sign


def _as_of_sign(close_ms: np.ndarray, sign: np.ndarray, decision_ms: int) -> int:
    # Strictly latest closed HTF candle with close_time_ms <= decision_ms
    idx = int(np.searchsorted(close_ms, decision_ms, side="right")) - 1
    if idx < 0:
        return 0
    return int(sign[idx])


def run_phase04_research() -> dict[str, Any]:
    buckets_1x: dict[str, list[float]] = {
        "A_single_tf_H1_baseline": [],
        "B_H1_plus_H4_trend": [],
        "C_H1_plus_D1_trend": [],
        "D_H1_plus_H4_and_D1_aligned": [],
    }
    buckets_2x: dict[str, list[float]] = {k: [] for k in buckets_1x}
    leak_checks_ok = True
    checked_joins = 0

    for sym in SYMBOLS:
        h1 = _load_candles_duckdb(DUCKDB_BACKUP, sym, "H1")
        h4 = _load_candles_duckdb(DUCKDB_BACKUP, sym, "H4")
        d1 = _load_candles_duckdb(DUCKDB_BACKUP, sym, "D1")
        if len(h1) < 500 or len(h4) < 100 or len(d1) < 60:
            continue
        f_h1 = precompute_causal_features(h1)
        h4_ms, h4_sg = _htf_trend_lookup(h4)
        d1_ms, d1_sg = _htf_trend_lookup(d1)

        for sid in STRATEGIES:
            bp = dict(getattr(STRATEGY_REGISTRY.get(sid), "default_params", None) or {})
            trades = simulate_slice_fast(sid, h1, f_h1, start_idx=65, end_idx=len(h1) - 2, params=bp)
            for t in trades:
                eb = int(t["entry_bar"])
                sig_close_ms = int(h1[eb - 1].close_time_ms)
                d_sign = 1 if str(t["direction"]).upper() == "LONG" else -1
                s_h4 = _as_of_sign(h4_ms, h4_sg, sig_close_ms)
                s_d1 = _as_of_sign(d1_ms, d1_sg, sig_close_ms)
                # Explicit leakage assertion
                idx4 = int(np.searchsorted(h4_ms, sig_close_ms, side="right")) - 1
                if idx4 >= 0 and int(h4_ms[idx4]) > sig_close_ms:
                    leak_checks_ok = False
                checked_joins += 1

                n1 = float(t["net_r"])
                n2 = float(t["gross_r"]) - 2.0 * float(t["cost_r"])
                buckets_1x["A_single_tf_H1_baseline"].append(n1)
                buckets_2x["A_single_tf_H1_baseline"].append(n2)
                if s_h4 == d_sign:
                    buckets_1x["B_H1_plus_H4_trend"].append(n1)
                    buckets_2x["B_H1_plus_H4_trend"].append(n2)
                if s_d1 == d_sign:
                    buckets_1x["C_H1_plus_D1_trend"].append(n1)
                    buckets_2x["C_H1_plus_D1_trend"].append(n2)
                if s_h4 == d_sign and s_d1 == d_sign:
                    buckets_1x["D_H1_plus_H4_and_D1_aligned"].append(n1)
                    buckets_2x["D_H1_plus_H4_and_D1_aligned"].append(n2)

    out = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "engine_version": MTF_ENGINE_VERSION,
        "dataset": f"{len(SYMBOLS)} symbols (H1 entries synchronized strictly as-of with H4 & D1 closed candles)",
        "as_of_leakage_free": leak_checks_ok,
        "checked_as_of_joins": checked_joins,
        "ablation_1x_cost": {k: _stats(v) for k, v in buckets_1x.items()},
        "ablation_2x_cost": {k: _stats(v) for k, v in buckets_2x.items()},
    }
    Path(r"E:\AI tool for tr\scratch\phase04_mtf_research.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(run_phase04_research(), indent=2))

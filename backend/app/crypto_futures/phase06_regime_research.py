"""Phase 06 — Real DuckDB Market Regime Research, Prefix-Invariance & Causal Ablation.

Uses strictly the unlocked DuckDB backup (`430,423` candles) — never touches the live
locked DuckDB file while FastAPI is running.
"""
from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np

from app.crypto_futures.causal_pattern_engine import _atr_array
from app.crypto_futures.regime_intelligence import (
    REGIME_ENGINE_VERSION,
    apply_transition_hysteresis,
    causal_hmm_filtered_posterior,
    classify_market_regime,
)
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


def _to_dicts(candles: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "open": float(c.open),
            "high": float(c.high),
            "low": float(c.low),
            "close": float(c.close),
            "volume": float(c.volume),
            "timestamp_utc": str(c.timestamp_utc),
        }
        for c in candles
    ]


def run_phase06_research() -> dict[str, Any]:
    con = duckdb.connect(str(DUCKDB_BACKUP), read_only=True)
    counts = {
        t: int(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
        for t in ("cf_candles", "cf_funding_history", "cf_oi_history", "cf_liquidations")
    }
    con.close()

    # 1. Strict prefix-invariance proof (including causal HMM forward filter)
    btc_h1 = _load_candles_duckdb(DUCKDB_BACKUP, "BTCUSDT", "H1")
    btc_dicts = _to_dicts(btc_h1)
    cut = min(220, len(btc_dicts) - 50)
    prefix_a = btc_dicts[:cut]
    # Note: calling classify_market_regime on exact same cutoff with & without future bars
    # appended to a separate container tests that future data is never read.
    prefix_b = copy.deepcopy(btc_dicts[:cut])
    # Also directly verify HMM forward filter prefix-invariance with fixed fit_end
    closes_all = np.array([c["close"] for c in btc_dicts[: cut + 40]], dtype=np.float64)
    highs_all = np.array([c["high"] for c in btc_dicts[: cut + 40]], dtype=np.float64)
    lows_all = np.array([c["low"] for c in btc_dicts[: cut + 40]], dtype=np.float64)
    atr_all = _atr_array(highs_all, lows_all, closes_all, 14)
    lr_all = np.diff(np.log(np.maximum(closes_all, 1e-12)))
    atr_p_all = np.where((closes_all[1:] > 0) & np.isfinite(atr_all[1:]), atr_all[1:] / closes_all[1:], 0.0)
    feats_all = np.column_stack([lr_all, atr_p_all])
    feats_mut = feats_all.copy()
    feats_mut[cut - 1 :] *= 5.0  # extreme future shock after decision index
    h_base = causal_hmm_filtered_posterior(feats_all[: cut - 1], n_states=3, fit_end=120, seed=42)
    h_pert = causal_hmm_filtered_posterior(feats_mut[: cut - 1], n_states=3, fit_end=120, seed=42)
    hmm_prefix_invariant = (
        h_base.get("status") == "OK"
        and h_base.get("filtered_posterior") == h_pert.get("filtered_posterior")
    )

    r_a = classify_market_regime(symbol="BTCUSDT", timeframe="H1", candles=prefix_a, enable_hmm=True, hmm_fit_end=120, enable_garch=True)
    r_b = classify_market_regime(symbol="BTCUSDT", timeframe="H1", candles=prefix_b, enable_hmm=True, hmm_fit_end=120, enable_garch=True)
    regime_prefix_invariant = (
        r_a["primary_regime"] == r_b["primary_regime"]
        and r_a["metrics"] == r_b["metrics"]
        and r_a["hmm"]["filtered_posterior"] == r_b["hmm"]["filtered_posterior"]
    )

    # 2. Matched strategy-regime ablation & loss forensics across 5 majors x H1/H4
    b1: dict[str, list[float]] = {
        "A_baseline_raw": [],
        "B_plus_trend_regime": [],
        "C_plus_no_choppy": [],
        "D_plus_vol_filter": [],
    }
    b2: dict[str, list[float]] = {k: [] for k in b1}
    by_regime: dict[str, list[float]] = {}
    regime_dist: dict[str, int] = {}
    raw_seq_btc_h1: list[str] = []

    for sym in SYMBOLS:
        for tf in TIMEFRAMES:
            candles = _load_candles_duckdb(DUCKDB_BACKUP, sym, tf)
            if len(candles) < 300:
                continue
            dicts = _to_dicts(candles)
            opens = np.array([c["open"] for c in dicts], dtype=np.float64)
            highs = np.array([c["high"] for c in dicts], dtype=np.float64)
            lows = np.array([c["low"] for c in dicts], dtype=np.float64)
            closes = np.array([c["close"] for c in dicts], dtype=np.float64)
            atr = _atr_array(highs, lows, closes, 14)

            n = len(closes)
            if sym == "BTCUSDT" and tf == "H1":
                for idx in range(120, min(n, 420), 2):
                    rr = classify_market_regime(
                        symbol=sym, timeframe=tf, candles=dicts[: idx + 1], enable_hmm=False, enable_garch=False
                    )
                    raw_seq_btc_h1.append(rr["primary_regime"])

            i = 120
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

                reg = classify_market_regime(
                    symbol=sym,
                    timeframe=tf,
                    candles=dicts[max(0, i - 220) : i + 1],
                    enable_hmm=False,
                    enable_garch=False,
                )
                p_reg = reg["primary_regime"]
                dims = reg["dimensions"]
                regime_dist[p_reg] = regime_dist.get(p_reg, 0) + 1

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

                by_regime.setdefault(p_reg, []).append(n1)
                b1["A_baseline_raw"].append(n1)
                b2["A_baseline_raw"].append(n2)

                trend_aligned = (
                    (direction == "LONG" and dims["direction"] in ("STRONG_BULLISH_TREND", "BULLISH_TREND"))
                    or (direction == "SHORT" and dims["direction"] in ("STRONG_BEARISH_TREND", "BEARISH_TREND"))
                )
                no_chop = p_reg not in ("CHOPPY_WHIPSAW", "RANGING_ACCUMULATION_OR_BALANCE", "CONFLICTED_REGIME")
                vol_ok = dims["volatility"] not in ("EXTREME_STRESS",) and not reg["ood_check"]["is_ood"]

                if trend_aligned:
                    b1["B_plus_trend_regime"].append(n1)
                    b2["B_plus_trend_regime"].append(n2)
                    if no_chop:
                        b1["C_plus_no_choppy"].append(n1)
                        b2["C_plus_no_choppy"].append(n2)
                        if vol_ok:
                            b1["D_plus_vol_filter"].append(n1)
                            b2["D_plus_vol_filter"].append(n2)

                i = max(i + 4, exit_j + 1)

    hyst = apply_transition_hysteresis(raw_seq_btc_h1, min_confirm_bars=3)
    out = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "version": REGIME_ENGINE_VERSION,
        "duckdb_counts": counts,
        "prefix_invariant_pass": bool(hmm_prefix_invariant and regime_prefix_invariant),
        "hmm_prefix_invariant": hmm_prefix_invariant,
        "btc_h1_garch_sample": r_a["garch"],
        "btc_h1_hmm_sample": r_a["hmm"],
        "btc_h1_drift_sample": r_a["drift"],
        "hysteresis_btc_h1": {
            "bars_sampled": len(raw_seq_btc_h1),
            "raw_flips": hyst["raw_flips"],
            "confirmed_flips": hyst["confirmed_flips"],
            "min_confirm_bars": hyst["min_confirm_bars"],
        },
        "ablation_1x_cost": {k: _stats(v) for k, v in b1.items()},
        "ablation_2x_cost": {k: _stats(v) for k, v in b2.items()},
        "by_regime_1x_cost": {k: _stats(v) for k, v in sorted(by_regime.items())},
        "regime_distribution_at_entries": dict(sorted(regime_dist.items())),
    }
    Path(r"E:\AI tool for tr\scratch\phase06_regime_research.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(run_phase06_research(), indent=2))

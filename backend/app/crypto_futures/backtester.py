"""Chronological Backtesting, Purged Walk-Forward & Stress Validation Engine (§14).

Strict anti-leakage controls:
- Closed candles only; bar i evaluates strictly slices [:i+1] and enters at bar i+1 open.
- Conservative intrabar fill: if both SL and TP hit in one bar, SL wins.
- Chronological Train (50%) / Validation (20%) / Out-of-Sample (30%) split +
  Purged Walk-Forward CV (with embargo gap between train and test folds).
- Realistic fee, slippage, and 8h funding stress matrices + parameter sensitivity
  + Monte Carlo trade-order bootstrap (1,000 resamples).
- Never promotes a strategy on historical win rate alone; requires positive net
  OOS expectancy and adequate sample size after stress tests.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime
from typing import Any

import numpy as np

from app.crypto_futures.models import FuturesCandle, TF_SECONDS_MAP
from app.crypto_futures.probability_engine import wilson_ci_95
from app.crypto_futures.strategies import STRATEGY_REGISTRY, CryptoFuturesStrategy


def _simulate_slice(
    strat: CryptoFuturesStrategy,
    candles: list[FuturesCandle],
    *,
    start_idx: int,
    end_idx: int,
    fee_bps_rt: float = 10.0,
    slippage_bps_rt: float = 4.0,
    funding_bps_8h: float = 1.0,
    params: dict[str, Any] | None = None,
    max_hold_bars: int = 48,
) -> list[dict[str, Any]]:
    closes = np.array([c.close for c in candles], dtype=np.float64)
    highs = np.array([c.high for c in candles], dtype=np.float64)
    lows = np.array([c.low for c in candles], dtype=np.float64)
    opens = np.array([c.open for c in candles], dtype=np.float64)
    vols = np.array([c.volume for c in candles], dtype=np.float64)
    tf_sec = TF_SECONDS_MAP.get(candles[0].timeframe.upper(), 3600) if candles else 3600

    trades: list[dict[str, Any]] = []
    i = max(65, start_idx)
    limit = min(end_idx, len(candles) - 2)
    while i < limit:
        ev = strat.evaluate_bars(closes[: i + 1], highs[: i + 1], lows[: i + 1], vols[: i + 1], params=params)
        if ev.direction not in ("LONG", "SHORT") or ev.stop_loss is None or ev.tp1 is None:
            i += 1
            continue
        # Enter on NEXT bar open (zero same-bar close lookahead)
        entry_bar = i + 1
        entry_px = float(opens[entry_bar])
        orig_risk = abs((ev.entry_ref or entry_px) - ev.stop_loss)
        if orig_risk <= 0 or entry_px <= 0:
            i += 1
            continue
        if ev.direction == "LONG":
            sl = entry_px - orig_risk
            tp = entry_px + abs((ev.tp2 or ev.tp1) - (ev.entry_ref or entry_px))
        else:
            sl = entry_px + orig_risk
            tp = entry_px - abs((ev.tp2 or ev.tp1) - (ev.entry_ref or entry_px))

        exit_bar = min(entry_bar + max_hold_bars, limit)
        outcome = "TIMEOUT"
        exit_px = float(closes[exit_bar])
        for j in range(entry_bar, exit_bar + 1):
            if ev.direction == "LONG":
                hit_sl = lows[j] <= sl
                hit_tp = highs[j] >= tp
            else:
                hit_sl = highs[j] >= sl
                hit_tp = lows[j] <= tp
            if hit_sl:
                outcome = "SL"
                exit_px = sl
                exit_bar = j
                break
            if hit_tp:
                outcome = "TP"
                exit_px = tp
                exit_bar = j
                break

        gross_move = (exit_px - entry_px) if ev.direction == "LONG" else (entry_px - exit_px)
        gross_r = gross_move / orig_risk
        risk_bps = (orig_risk / entry_px) * 10000.0
        hold_hours = ((exit_bar - entry_bar + 1) * tf_sec) / 3600.0
        fund_cost_bps = funding_bps_8h * (hold_hours / 8.0)
        tot_cost_bps = fee_bps_rt + slippage_bps_rt + fund_cost_bps
        cost_r = tot_cost_bps / max(risk_bps, 1.0)
        net_r = gross_r - cost_r

        trades.append({
            "entry_bar": entry_bar,
            "exit_bar": exit_bar,
            "entry_time": candles[entry_bar].timestamp_utc,
            "exit_time": candles[exit_bar].timestamp_utc,
            "direction": ev.direction,
            "outcome": outcome,
            "gross_r": round(gross_r, 4),
            "cost_r": round(cost_r, 4),
            "net_r": round(net_r, 4),
            "hold_hours": round(hold_hours, 2),
        })
        i = exit_bar + 1  # No overlapping positions per single strategy-symbol
    return trades


def _metrics_from_trades(trades: list[dict[str, Any]]) -> dict[str, Any]:
    if not trades:
        return {"trades": 0, "wins": 0, "losses": 0, "win_rate_pct": None, "wilson_ci_95": {"low_pct": None, "high_pct": None}, "profit_factor": None, "profit_factor_status": "NO_RESOLVED_TRADES", "expectancy_r": None, "total_r": 0.0, "max_dd_r": 0.0, "avg_hold_h": None}
    rs = [float(t["net_r"]) for t in trades]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r < 0]
    gp = sum(wins)
    gl = abs(sum(losses))
    eq = peak = dd = 0.0
    for r in rs:
        eq += r
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    ci_lo, ci_hi = wilson_ci_95(len(wins), len(wins) + len(losses))
    if gl > 1e-9:
        pf: float | None = round(gp / gl, 3)
        pf_status = "DEFINED"
    else:
        pf = None
        pf_status = "UNDEFINED — NO LOSSES OBSERVED" if gp > 0 else "UNDEFINED — ZERO PNL"
    return {
        "trades": len(rs),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / len(rs) * 100.0, 2),
        "wilson_ci_95": {"low_pct": ci_lo, "high_pct": ci_hi},
        "profit_factor": pf,
        "profit_factor_status": pf_status,
        "expectancy_r": round(sum(rs) / len(rs), 4),
        "total_r": round(sum(rs), 3),
        "max_dd_r": round(dd, 3),
        "avg_hold_h": round(sum(float(t["hold_hours"]) for t in trades) / len(trades), 2),
    }


def _monte_carlo_bootstrap(net_rs: list[float], iterations: int = 1000, seed: int = 42) -> dict[str, Any]:
    if len(net_rs) < 5:
        return {"status": "INSUFFICIENT_TRADES", "iterations": 0}
    rng = random.Random(seed)
    finals: list[float] = []
    dds: list[float] = []
    n = len(net_rs)
    for _ in range(iterations):
        sample = [net_rs[rng.randrange(n)] for _ in range(n)]
        eq = peak = dd = 0.0
        for r in sample:
            eq += r
            peak = max(peak, eq)
            dd = max(dd, peak - eq)
        finals.append(eq)
        dds.append(dd)
    finals.sort()
    dds.sort()
    return {
        "status": "COMPLETED",
        "iterations": iterations,
        "final_r_p05": round(finals[int(0.05 * iterations)], 3),
        "final_r_p50": round(finals[int(0.50 * iterations)], 3),
        "final_r_p95": round(finals[int(0.95 * iterations)], 3),
        "max_dd_r_p50": round(dds[int(0.50 * iterations)], 3),
        "max_dd_r_p95": round(dds[int(0.95 * iterations)], 3),
        "prob_positive_pct": round(sum(1 for x in finals if x > 0) / iterations * 100.0, 2),
    }


def run_strategy_validation(
    strategy_id: str,
    symbol: str,
    timeframe: str,
    candles: list[FuturesCandle],
    *,
    embargo_bars: int = 8,
    n_folds: int = 3,
    min_oos_trades: int = 15,
) -> dict[str, Any]:
    strat = STRATEGY_REGISTRY.get(strategy_id)
    now_iso = datetime.now(UTC).isoformat()
    if strat is None:
        return {"strategy_id": strategy_id, "symbol": symbol, "timeframe": timeframe, "status": "UNKNOWN_STRATEGY", "tested_at_utc": now_iso}
    if strat.requires_derivatives or strat.requires_orderflow:
        return {
            "strategy_id": strategy_id,
            "symbol": symbol.upper(),
            "timeframe": timeframe.upper(),
            "status": "NOT_TESTED_NEEDS_DERIVATIVES",
            "reason": "Strategy requires live historical derivatives/order-flow time series beyond OHLCV candles.",
            "oos_trades": 0,
            "tested_at_utc": now_iso,
        }
    closed = [c for c in candles if c.is_closed]
    n = len(closed)
    if n < 220:
        return {
            "strategy_id": strategy_id,
            "symbol": symbol.upper(),
            "timeframe": timeframe.upper(),
            "status": "INSUFFICIENT_SAMPLE",
            "reason": f"Only {n} closed bars (need >=220 for chronological train/val/OOS + embargo).",
            "oos_trades": 0,
            "tested_at_utc": now_iso,
        }

    # Chronological 50% / 20% / 30% split with embargo gaps
    t_end = int(n * 0.50)
    v_start = t_end + embargo_bars
    v_end = int(n * 0.70)
    o_start = v_end + embargo_bars

    train_tr = _simulate_slice(strat, closed, start_idx=65, end_idx=t_end)
    val_tr = _simulate_slice(strat, closed, start_idx=v_start, end_idx=v_end)
    oos_tr = _simulate_slice(strat, closed, start_idx=o_start, end_idx=n - 1)

    train_m = _metrics_from_trades(train_tr)
    val_m = _metrics_from_trades(val_tr)
    oos_m = _metrics_from_trades(oos_tr)

    # Purged Walk-Forward CV across n_folds contiguous OOS windows
    wf_folds: list[dict[str, Any]] = []
    wf_oos_trades: list[dict[str, Any]] = []
    usable_start = 120
    fold_len = max(60, (n - usable_start) // (n_folds + 1))
    for f in range(n_folds):
        f_test_start = usable_start + (f + 1) * fold_len + embargo_bars
        f_test_end = min(n - 1, f_test_start + fold_len - embargo_bars)
        if f_test_start >= f_test_end - 10:
            continue
        ftr = _simulate_slice(strat, closed, start_idx=f_test_start, end_idx=f_test_end)
        wf_oos_trades.extend(ftr)
        wf_folds.append({"fold": f + 1, "start_idx": f_test_start, "end_idx": f_test_end, **_metrics_from_trades(ftr)})

    # Cost/slippage/funding stress on OOS tail
    stress_base = oos_m
    stress_15x = _metrics_from_trades(_simulate_slice(strat, closed, start_idx=o_start, end_idx=n - 1, fee_bps_rt=15.0, slippage_bps_rt=6.0, funding_bps_8h=2.0))
    stress_20x = _metrics_from_trades(_simulate_slice(strat, closed, start_idx=o_start, end_idx=n - 1, fee_bps_rt=20.0, slippage_bps_rt=10.0, funding_bps_8h=3.0))

    # Parameter sensitivity (±20% on sl_atr)
    sl_def = float(strat.default_params.get("sl_atr", 1.6))
    sens_tight = _metrics_from_trades(_simulate_slice(strat, closed, start_idx=o_start, end_idx=n - 1, params={"sl_atr": round(sl_def * 0.8, 2)}))
    sens_wide = _metrics_from_trades(_simulate_slice(strat, closed, start_idx=o_start, end_idx=n - 1, params={"sl_atr": round(sl_def * 1.2, 2)}))

    mc = _monte_carlo_bootstrap([float(t["net_r"]) for t in oos_tr])

    oos_n = int(oos_m["trades"])
    oos_exp = oos_m["expectancy_r"]
    s15_exp = stress_15x["expectancy_r"]

    # Degradation check: compare latest walk-forward fold against earlier folds
    degradation_flag = False
    degradation_note = "Insufficient folds for degradation check."
    if len(wf_folds) >= 2 and wf_folds[0].get("expectancy_r") is not None and wf_folds[-1].get("expectancy_r") is not None:
        drop = float(wf_folds[-1]["expectancy_r"]) - float(wf_folds[0]["expectancy_r"])
        degradation_flag = drop <= -0.35
        degradation_note = f"Fold delta (last-first): {drop:+.4f}R" + (" [DEGRADATION WARNING]" if degradation_flag else " [STABLE]")

    # Regime-conditioned OOS breakdown (volatility tertile / realized bar move proxy, strictly causal)
    regime_buckets: dict[str, list[dict[str, Any]]] = {"HIGH_VOL": [], "LOW_VOL": []}
    if oos_tr:
        vols_all = [abs(closed[t["entry_bar"]].high - closed[t["entry_bar"]].low) / max(1e-9, closed[t["entry_bar"]].open) for t in oos_tr if t["entry_bar"] < len(closed)]
        med_v = float(np.median(vols_all)) if vols_all else 0.0
        for t in oos_tr:
            if t["entry_bar"] >= len(closed):
                continue
            bv = abs(closed[t["entry_bar"]].high - closed[t["entry_bar"]].low) / max(1e-9, closed[t["entry_bar"]].open)
            regime_buckets["HIGH_VOL" if bv >= med_v else "LOW_VOL"].append(t)
    regime_breakdown = {k: _metrics_from_trades(v) for k, v in regime_buckets.items()}

    wf_comb = _metrics_from_trades(wf_oos_trades)
    wf_exp = wf_comb.get("expectancy_r")
    oos_dd = float(oos_m["max_dd_r"] or 0.0)

    if oos_n < min_oos_trades:
        if oos_n > 0 and oos_exp is not None and oos_exp > 0:
            status = "POSITIVE_BUT_INSUFFICIENT_SAMPLE"
            reason = f"Positive base OOS ({oos_exp}R) but only {oos_n} trades (< {min_oos_trades} minimum); NOT validated."
        else:
            status = "INSUFFICIENT_SAMPLE"
            reason = f"OOS trades ({oos_n}) < required minimum ({min_oos_trades})."
    elif oos_exp is not None and oos_exp <= 0:
        status = "NEGATIVE_EXPECTANCY"
        reason = f"Negative OOS net expectancy ({oos_exp}R) after realistic fees/slippage/funding."
    elif s15_exp is not None and s15_exp <= 0:
        status = "FRAGILE_STRESS"
        reason = f"Positive base OOS ({oos_exp}R) turned non-positive under 1.5x cost/slippage stress ({s15_exp}R)."
    elif wf_exp is None or float(wf_exp) <= 0:
        status = "FRAGILE_STRESS"
        reason = f"Single-tail OOS positive ({oos_exp}R) but combined 3-fold walk-forward expectancy non-positive ({wf_exp}R); rejected."
    elif oos_dd > 10.0:
        status = "FRAGILE_STRESS"
        reason = f"Positive OOS ({oos_exp}R) and WF ({wf_exp}R) but max drawdown {oos_dd}R exceeds 10.0R limit."
    else:
        status = "VALIDATED_OOS"
        reason = f"Positive OOS ({oos_exp}R, n={oos_n}), WF ({wf_exp}R), 1.5x stress ({s15_exp}R), and DD={oos_dd}R <= 10R."

    return {
        "strategy_id": strategy_id,
        "symbol": symbol.upper(),
        "timeframe": timeframe.upper(),
        "bars_total": n,
        "period_start_utc": closed[0].timestamp_utc,
        "period_end_utc": closed[-1].timestamp_utc,
        "status": status,
        "reason": reason,
        "train": train_m,
        "validation": val_m,
        "oos": oos_m,
        "oos_trades": oos_n,
        "oos_win_rate_pct": oos_m["win_rate_pct"],
        "oos_wilson_ci_95": oos_m["wilson_ci_95"],
        "oos_profit_factor": oos_m["profit_factor"],
        "oos_profit_factor_status": oos_m["profit_factor_status"],
        "oos_expectancy_r": oos_m["expectancy_r"],
        "oos_max_dd_pct": oos_m["max_dd_r"],  # R-unit drawdown proxy labeled explicitly
        "walk_forward_folds": wf_folds,
        "walk_forward_combined": wf_comb,
        "degradation_detected": degradation_flag,
        "degradation_note": degradation_note,
        "regime_conditioned_oos": regime_breakdown,
        "stress": {"base_10_4_1": stress_base, "stress_15_6_2": stress_15x, "stress_20_10_3": stress_20x},
        "sensitivity": {"sl_minus_20pct": sens_tight, "sl_base": oos_m, "sl_plus_20pct": sens_wide},
        "monte_carlo": mc,
        "tested_at_utc": now_iso,
        "anti_lookahead_note": "Closed candles only, bar i signal enters bar i+1 open, SL wins on same-bar tie, embargo gap between splits.",
    }

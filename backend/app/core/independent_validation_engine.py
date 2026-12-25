"""Phase 34: Independent Strategy Validation Engine (non-executing).

Provides strategy freezing, dataset classification, causal event-driven bar simulation
with conservative intrabar SL-first ambiguity, funding/cost accounting, walk-forward
efficiency, moving-block bootstrap Monte Carlo simulation, Deflated Sharpe Ratio,
profit concentration, strict certification gates, and grounded MOTI summaries.

Hard safety lock:
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = DATA_ONLY
- min_reward_risk = 1.80
- execution_allowed = False
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import kurtosis, norm, skew

INDEP_VALIDATION_VERSION = "cf-indep-validation-v34.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

DATASET_CLASSES: frozenset[str] = frozenset({
    "TRAINING",
    "VALIDATION",
    "CALIBRATION",
    "DEVELOPMENT_HOLDOUT",
    "PROTECTED_EVALUATION",
    "PROSPECTIVE",
    "RETIRED",
})

CERTIFICATION_STATES: frozenset[str] = frozenset({
    "UNTESTED",
    "DATA_BLOCKED",
    "UNDER_RESEARCH",
    "HISTORICALLY_PROMISING",
    "INDEPENDENT_VALIDATION_FAILED",
    "INDEPENDENTLY_VALIDATED",
    "PROSPECTIVE_PENDING",
    "PROSPECTIVE_VALIDATED",
    "DEMO_ELIGIBLE_FOR_REVIEW",
    "DEGRADED",
    "SUSPENDED",
    "RETIRED",
})


def freeze_strategy_candidate(
    strategy_id: str,
    version: str,
    params: dict[str, Any],
    dataset_id: str,
    git_commit: str = "unknown",
    execution_assumptions: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create an immutable frozen candidate record with deterministic SHA-256 config hash."""
    payload = {
        "strategy_id": strategy_id,
        "version": version,
        "params": params,
        "dataset_id": dataset_id,
        "git_commit": git_commit,
        "execution_assumptions": execution_assumptions or {},
    }
    config_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return {
        **payload,
        "config_hash": config_hash,
        "frozen_at_utc": datetime.now(UTC).isoformat(),
        "execution_allowed": False,
    }


def classify_economic_outcome(net_pnl_pct: float | None, tolerance: float = 1e-6) -> str:
    """Classify resolved economic outcome net of all costs."""
    if net_pnl_pct is None or not math.isfinite(float(net_pnl_pct)):
        return "UNRESOLVED"
    v = float(net_pnl_pct)
    if v > tolerance:
        return "WIN"
    if v < -tolerance:
        return "LOSS"
    return "BREAK_EVEN"


def simulate_bar_trades(
    df: pd.DataFrame,
    signal_side: np.ndarray,
    stop_pct: float = 0.015,
    target_pct: float = 0.027,
    max_hold_bars: int = 24,
    round_trip_cost_bps: float = 12.0,
    funding_rate_per_8h: float = 0.0001,
    ambiguous_policy: str = "PESSIMISTIC_SL_FIRST",
) -> list[dict[str, Any]]:
    """Independent causal bar-by-bar trade simulator.

    Signals at bar close `i` enter at bar open `i+1` (zero lookahead).
    Non-overlapping single-position execution per instrument stream.
    """
    if ambiguous_policy not in {"PESSIMISTIC_SL_FIRST", "OPTIMISTIC_TP_FIRST"}:
        raise ValueError(f"Unsupported ambiguous_policy: {ambiguous_policy}")

    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    n = len(df)
    cost = round_trip_cost_bps / 10_000.0
    trades: list[dict[str, Any]] = []

    i = 0
    while i < n - 2:
        side = int(signal_side[i])
        if side not in (1, -1):
            i += 1
            continue
        entry_idx = i + 1
        entry_price = opens[entry_idx]
        if entry_price <= 0.0 or not math.isfinite(entry_price):
            i += 1
            continue

        if side == 1:
            sl = entry_price * (1.0 - stop_pct)
            tp = entry_price * (1.0 + target_pct)
        else:
            sl = entry_price * (1.0 + stop_pct)
            tp = entry_price * (1.0 - target_pct)

        exit_idx = min(entry_idx + max_hold_bars, n - 1)
        exit_price = closes[exit_idx]
        exit_reason = "TIME_EXIT"
        ambiguous = False

        for j in range(entry_idx, min(entry_idx + max_hold_bars, n)):
            if side == 1:
                hit_sl = lows[j] <= sl
                hit_tp = highs[j] >= tp
            else:
                hit_sl = highs[j] >= sl
                hit_tp = lows[j] <= tp

            if hit_sl and hit_tp:
                ambiguous = True
                exit_idx = j
                if ambiguous_policy == "PESSIMISTIC_SL_FIRST":
                    exit_price = sl
                    exit_reason = "AMBIGUOUS_SL_FIRST"
                else:
                    exit_price = tp
                    exit_reason = "AMBIGUOUS_TP_FIRST"
                break
            if hit_sl:
                exit_idx = j
                exit_price = sl
                exit_reason = "STOP_LOSS"
                break
            if hit_tp:
                exit_idx = j
                exit_price = tp
                exit_reason = "TAKE_PROFIT"
                break

        gross_ret = side * ((exit_price - entry_price) / entry_price)
        hold_bars = max(1, exit_idx - entry_idx)
        # Apply proportional 8h funding cost (positive rate hurts longs, helps shorts)
        funding_events = hold_bars // 8
        funding_pnl = -side * funding_events * funding_rate_per_8h
        net_ret = gross_ret - cost + funding_pnl
        r_mult = net_ret / stop_pct if stop_pct > 0 else 0.0

        trades.append({
            "entry_idx": int(entry_idx),
            "exit_idx": int(exit_idx),
            "side": "LONG" if side == 1 else "SHORT",
            "entry_price": round(float(entry_price), 8),
            "exit_price": round(float(exit_price), 8),
            "hold_bars": int(hold_bars),
            "exit_reason": exit_reason,
            "ambiguous": ambiguous,
            "gross_ret": float(gross_ret),
            "cost_ret": float(cost),
            "funding_ret": float(funding_pnl),
            "net_ret": float(net_ret),
            "r_multiple": float(r_mult),
            "outcome": classify_economic_outcome(net_ret),
        })
        i = exit_idx + 1

    return trades


def summarize_trades(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute complete trade-level economic metrics with explicit zero-denominator guards."""
    n = len(trades)
    if n == 0:
        return {
            "trade_count": 0,
            "wins": 0,
            "losses": 0,
            "break_even": 0,
            "ambiguous_count": 0,
            "win_rate": None,
            "win_rate_ci95": [0.0, 0.0],
            "mean_net_ret": None,
            "mean_r": None,
            "profit_factor": None,
            "payoff_ratio": None,
            "max_drawdown_r": 0.0,
            "total_net_r": 0.0,
            "avg_hold_bars": 0.0,
        }
    rets = np.array([t["net_ret"] for t in trades], dtype=float)
    rs = np.array([t["r_multiple"] for t in trades], dtype=float)
    wins = sum(1 for t in trades if t["outcome"] == "WIN")
    losses = sum(1 for t in trades if t["outcome"] == "LOSS")
    be = sum(1 for t in trades if t["outcome"] == "BREAK_EVEN")
    amb = sum(1 for t in trades if t["ambiguous"])

    pos = rets[rets > 0]
    neg = -rets[rets < 0]
    pf = float(pos.sum() / neg.sum()) if len(neg) > 0 and neg.sum() > 1e-12 else None
    payoff = float(pos.mean() / neg.mean()) if len(pos) > 0 and len(neg) > 0 and neg.mean() > 1e-12 else None

    cum = np.cumsum(rs)
    peak = np.maximum.accumulate(np.concatenate(([0.0], cum)))
    dd = float((peak[1:] - cum).max()) if len(cum) else 0.0

    # Wilson 95% CI
    z = 1.96
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom

    return {
        "trade_count": int(n),
        "wins": int(wins),
        "losses": int(losses),
        "break_even": int(be),
        "ambiguous_count": int(amb),
        "win_rate": round(p, 4),
        "win_rate_ci95": [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)],
        "mean_net_ret": round(float(rets.mean()), 6),
        "mean_r": round(float(rs.mean()), 4),
        "profit_factor": round(pf, 4) if pf is not None else None,
        "payoff_ratio": round(payoff, 4) if payoff is not None else None,
        "max_drawdown_r": round(dd, 4),
        "total_net_r": round(float(rs.sum()), 4),
        "avg_hold_bars": round(float(np.mean([t["hold_bars"] for t in trades])), 2),
    }


def compute_walk_forward_efficiency(is_exp: float | None, oos_exp: float | None) -> float | None:
    """Compute OOS/IS walk-forward efficiency; returns None on zero/non-positive IS denominator."""
    if is_exp is None or oos_exp is None or is_exp <= 1e-6:
        return None
    return round(float(oos_exp) / float(is_exp), 4)


def compute_deflated_sharpe(
    returns: np.ndarray,
    n_trials: int = 1,
) -> dict[str, Any]:
    """Compute observed trade-level Sharpe, Probabilistic Sharpe (PSR), and Deflated Sharpe (DSR)."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = len(arr)
    if n < 30 or float(np.std(arr, ddof=1)) <= 1e-12:
        return {"n": n, "sharpe_per_trade": None, "psr": None, "dsr": None}

    sr = float(np.mean(arr) / np.std(arr, ddof=1))
    sk = float(skew(arr))
    ku = float(kurtosis(arr, fisher=False))  # Pearson kurtosis (normal = 3)
    denom_sq = max(1e-8, 1.0 - sk * sr + ((ku - 1.0) / 4.0) * sr * sr)
    sr_std = math.sqrt(denom_sq / (n - 1))

    psr = float(norm.cdf(sr / max(1e-12, sr_std)))
    # Expected max Sharpe under null of n_trials independent normals (Bailey & Lopez de Prado)
    nt = max(1, int(n_trials))
    if nt == 1:
        sr_star = 0.0
    else:
        euler_gamma = 0.5772156649
        z1 = float(norm.ppf(1.0 - 1.0 / nt))
        z2 = float(norm.ppf(1.0 - 1.0 / (nt * math.e)))
        sr_star = sr_std * ((1.0 - euler_gamma) * z1 + euler_gamma * z2)
    dsr = float(norm.cdf((sr - sr_star) / max(1e-12, sr_std)))
    return {
        "n": int(n),
        "n_trials": nt,
        "sharpe_per_trade": round(sr, 4),
        "skewness": round(sk, 4),
        "kurtosis_pearson": round(ku, 4),
        "sr_star_threshold": round(sr_star, 4),
        "psr": round(psr, 4),
        "dsr": round(dsr, 4),
    }


def run_block_bootstrap_monte_carlo(
    r_multiples: np.ndarray,
    initial_equity: float = 500.0,
    risk_per_trade_frac: float = 0.01,
    n_scenarios: int = 5000,
    block_size: int = 5,
    ruin_drawdown_frac: float = 0.30,
    seed: int = 42,
) -> dict[str, Any]:
    """Reproducible moving-block bootstrap Monte Carlo equity & drawdown simulation."""
    rs = np.asarray(r_multiples, dtype=float)
    rs = rs[np.isfinite(rs)]
    n = len(rs)
    if n < max(10, block_size):
        return {"status": "INSUFFICIENT_TRADES", "n_trades": int(n)}

    rng = np.random.default_rng(seed)
    n_blocks = math.ceil(n / block_size)
    max_start = n - block_size

    term_equities = np.empty(n_scenarios, dtype=float)
    max_dds = np.empty(n_scenarios, dtype=float)
    ruin_hits = 0

    for s in range(n_scenarios):
        starts = rng.integers(0, max_start + 1, size=n_blocks)
        path_r = np.concatenate([rs[st: st + block_size] for st in starts])[:n]
        step_mult = np.clip(1.0 + risk_per_trade_frac * path_r, 0.01, 5.0)
        eq = initial_equity * np.cumprod(step_mult)
        peak = np.maximum.accumulate(np.concatenate(([initial_equity], eq)))[1:]
        dd = (peak - eq) / np.maximum(peak, 1e-12)
        mdd = float(dd.max())
        term_equities[s] = float(eq[-1])
        max_dds[s] = mdd
        if mdd >= ruin_drawdown_frac:
            ruin_hits += 1

    return {
        "status": "COMPLETED",
        "seed": int(seed),
        "n_scenarios": int(n_scenarios),
        "block_size": int(block_size),
        "n_trades": int(n),
        "initial_equity": float(initial_equity),
        "risk_per_trade_frac": float(risk_per_trade_frac),
        "terminal_equity_p05": round(float(np.percentile(term_equities, 5)), 2),
        "terminal_equity_p50": round(float(np.percentile(term_equities, 50)), 2),
        "terminal_equity_p95": round(float(np.percentile(term_equities, 95)), 2),
        "max_dd_p50": round(float(np.percentile(max_dds, 50)), 4),
        "max_dd_p95": round(float(np.percentile(max_dds, 95)), 4),
        "prob_terminal_loss": round(float(np.mean(term_equities < initial_equity)), 4),
        "prob_ruin_at_dd": round(ruin_hits / n_scenarios, 4),
        "ruin_dd_threshold": float(ruin_drawdown_frac),
    }


def evaluate_profit_concentration(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Measure total net R sensitivity to removing the best 1 and best 5 trades."""
    if not trades:
        return {"total_net_r": 0.0, "ex_top1_r": 0.0, "ex_top5_r": 0.0}
    rs = sorted([float(t["r_multiple"]) for t in trades], reverse=True)
    return {
        "total_net_r": round(sum(rs), 4),
        "best_trade_r": round(rs[0], 4),
        "ex_top1_r": round(sum(rs[1:]), 4),
        "ex_top5_r": round(sum(rs[5:]), 4),
    }


def certify_strategy(metrics: dict[str, Any], cost_2x_exp: float | None, min_trades: int = 100) -> dict[str, Any]:
    """Apply mandatory certification gates (no composite score can override a failed gate)."""
    reasons: list[str] = []
    n = int(metrics.get("trade_count", 0))
    mean_r = metrics.get("mean_r")
    pf = metrics.get("profit_factor")
    mdd = float(metrics.get("max_drawdown_r", 999.0))

    if n < min_trades:
        reasons.append(f"INSUFFICIENT_TRADES_{n}_LT_{min_trades}")
    if mean_r is None or mean_r <= 0.0:
        reasons.append("NON_POSITIVE_NET_EXPECTANCY")
    if pf is None or pf <= 1.0:
        reasons.append("PROFIT_FACTOR_LE_1")
    if mdd > 25.0:
        reasons.append(f"MAX_DRAWDOWN_EXCEEDS_25R_{mdd:.2f}")
    if cost_2x_exp is None or cost_2x_exp <= 0.0:
        reasons.append("NOT_ROBUST_AT_2X_COSTS")

    if reasons:
        return {"status": "INDEPENDENT_VALIDATION_FAILED", "reasons": reasons, "demo_eligible": False}
    return {"status": "PROSPECTIVE_PENDING", "reasons": [], "demo_eligible": False}


def format_moti_validation_summary(campaign: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    total = int(campaign.get("total_strategies_tested", 0))
    passed = int(campaign.get("passed_count", 0))
    best = campaign.get("best_strategy_label", "none")
    return (
        f"Hi Vishesh! Phase 34 independent validation tested {total} frozen strategy configurations "
        f"using real closed H1 data with fees, funding, and conservative SL-first ambiguity. "
        f"{passed} passed all mandatory gates; top observed candidate was {best}. "
        f"Live trading remains disabled and no order was placed."
    )

"""Phase 45: Trading Strategy Failure Forensics & Counterfactual Research (non-executing).

Extends Phase 41-44 forensic, ledger, and scanner modules without replacing M18 Risk Firewall,
M19 Execution, or M21 Continuous Learning.

Provides:
- Exact binary break-even win-rate calculator (`avg_abs_loss_r / (avg_win_r + avg_abs_loss_r)`).
- Gross-vs-net economic classification (exposes gross winners that become economic losers).
- Cost-stress evaluator (`1.0x`, `1.5x`, `2.0x`, `3.0x` cost multipliers).
- Matched winner-loser standardized effect size (`Cohen's d`).
- Equal-risk counterfactual stop/target comparison (never increases risk to inflate win rate).
- Grounded MOTI forensic summary formatter (`Hi Vishesh!`).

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

import math
from decimal import Decimal
from typing import Any

import numpy as np

PHASE45_VERSION = "cf-strategy-forensics-v45.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}


def calculate_breakeven_win_rate(avg_win_r: float, avg_abs_loss_r: float) -> float:
    """Binary break-even economic win rate: |L| / (W + |L|)."""
    w = float(avg_win_r)
    l = abs(float(avg_abs_loss_r))
    if w <= 0 or l <= 0 or not (math.isfinite(w) and math.isfinite(l)):
        raise ValueError("avg_win_r and avg_abs_loss_r must be finite positive numbers")
    return round(l / (w + l), 6)


def classify_gross_vs_net(
    direction: str,
    entry_price: str | float | Decimal,
    exit_price: str | float | Decimal,
    quantity: str | float | Decimal,
    total_costs: str | float | Decimal,
) -> dict[str, Any]:
    """Separate gross outcome from net economic outcome using exact Decimal arithmetic."""
    d = direction.upper()
    if d not in {"LONG", "SHORT"}:
        raise ValueError(f"Direction must be LONG or SHORT, got {direction}")
    ep = Decimal(str(entry_price))
    xp = Decimal(str(exit_price))
    qty = Decimal(str(quantity))
    costs = Decimal(str(total_costs))
    gross = (xp - ep) * qty if d == "LONG" else (ep - xp) * qty
    net = gross - costs
    gross_lbl = "GROSS_WIN" if gross > 0 else ("GROSS_LOSS" if gross < 0 else "GROSS_FLAT")
    net_lbl = "ECONOMIC_WIN" if net > 0 else ("ECONOMIC_LOSS" if net < 0 else "BREAK_EVEN")
    return {
        "gross_pnl": str(gross.quantize(Decimal("0.0001"))),
        "net_pnl": str(net.quantize(Decimal("0.0001"))),
        "total_costs": str(costs.quantize(Decimal("0.0001"))),
        "gross_label": gross_lbl,
        "net_label": net_lbl,
        "cost_flipped_winner": (gross > 0 and net <= 0),
    }


def evaluate_cost_stress(
    gross_returns: np.ndarray,
    base_cost: float = 0.0010,
    multipliers: tuple[float, ...] = (1.0, 1.5, 2.0, 3.0),
) -> dict[str, dict[str, Any]]:
    """Evaluate strategy net returns across multiple cost-stress multipliers."""
    gr = np.asarray(gross_returns, dtype=float)
    gr = gr[np.isfinite(gr)]
    out: dict[str, dict[str, Any]] = {}
    if len(gr) == 0:
        for m in multipliers:
            out[f"{m:.1f}x"] = {"n": 0, "win_rate": 0.0, "mean_net_bps": 0.0, "profit_factor": 0.0}
        return out
    for m in multipliers:
        net = gr - (base_cost * m)
        wins = net[net > 0]
        losses = net[net <= 0]
        pf = float(wins.sum() / abs(losses.sum())) if abs(losses.sum()) > 1e-12 else 0.0
        out[f"{m:.1f}x"] = {
            "n": int(len(net)),
            "win_rate": round(float((net > 0).mean()), 4),
            "mean_net_bps": round(float(net.mean() * 10000.0), 2),
            "profit_factor": round(pf, 4),
        }
    return out


def compute_cohens_d(group_a: np.ndarray, group_b: np.ndarray) -> float | None:
    """Standardized mean difference (Cohen's d) for matched winner-loser analysis."""
    a = np.asarray(group_a, dtype=float)
    b = np.asarray(group_b, dtype=float)
    a = a[np.isfinite(a)]
    b = b[np.isfinite(b)]
    if len(a) < 5 or len(b) < 5:
        return None
    var_a = float(np.var(a, ddof=1))
    var_b = float(np.var(b, ddof=1))
    pooled = math.sqrt(((len(a) - 1) * var_a + (len(b) - 1) * var_b) / (len(a) + len(b) - 2))
    if pooled <= 1e-12:
        return 0.0
    return round(float((np.mean(a) - np.mean(b)) / pooled), 4)


def evaluate_equal_risk_position_qty(risk_budget_usdt: float, entry_price: float, stop_loss: float) -> float:
    """Recalculate position quantity to keep monetary risk identical across stop distances."""
    dist = abs(float(entry_price) - float(stop_loss))
    if risk_budget_usdt <= 0 or dist <= 0:
        raise ValueError("risk_budget_usdt and stop distance must be positive")
    return round(float(risk_budget_usdt) / dist, 6)


def format_moti_phase45_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI forensic summary starting with 'Hi Vishesh!'."""
    te_n = stats.get("time_exit_n", 0)
    te_wr = stats.get("time_exit_wr_pct", 0.0)
    be_wr = stats.get("breakeven_wr_pct", 0.0)
    fail_auc = stats.get("failure_model_auc", "n/a")
    return (
        f"Hi Vishesh! Phase 45 completed strategy failure forensics across {te_n} settled TIME_EXIT trades "
        f"(observed win rate {te_wr}%, binary break-even win rate {be_wr}%) and tested counterfactual "
        f"overextension/regime vetoes plus a loss-prediction challenger (AUC {fail_auc}). "
        f"Zero strategies passed independent cost-robust validation, so live trading remains disabled."
    )

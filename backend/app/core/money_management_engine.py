"""Phase 22 Advanced Money Management, Capital-Aware Risk & Milestone Engine.

Version: cf-money-management-v22.0.0

Non-executing calculation engine that adapts position size to actual capital,
strict remaining daily/weekly/portfolio risk budgets, drawdown restrictions,
and instrument step/notional rules — never rounds up past risk limits, never
widens protective stops, and never enables order execution.

Safety lock (non-overridable):
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = "DATA_ONLY"
- min_reward_risk = 1.80
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime
from decimal import Decimal, ROUND_DOWN
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

MONEY_MGMT_VERSION = "cf-money-management-v22.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
}

MILESTONES: tuple[float, ...] = (50.0, 60.0, 70.0, 80.0)


def _dec(val: float | int | str | Decimal) -> Decimal:
    return Decimal(str(val))


def _q8(val: Decimal) -> str:
    return format(val.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN), "f")


class SizingPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    account_profile_id: str = "manual-preview"
    account_source: str = "MANUAL_UNVERIFIED"
    account_currency: str = "USDT"
    balance: Decimal = Field(gt=0)
    equity: Decimal = Field(ge=0)
    available_margin: Decimal = Field(ge=0)
    risk_per_trade_pct: Decimal = Field(gt=0, le=10)
    remaining_daily_risk_usd: Decimal | None = Field(default=None, ge=0)
    remaining_weekly_risk_usd: Decimal | None = Field(default=None, ge=0)
    remaining_portfolio_risk_usd: Decimal | None = Field(default=None, ge=0)
    current_drawdown_pct: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    symbol: str = "BTCUSDT"
    venue: str = "BINANCE_FUTURES"
    direction: str = Field(pattern=r"^(LONG|SHORT|BUY|SELL)$")
    timeframe: str = "H1"
    entry_price: Decimal = Field(gt=0)
    stop_loss: Decimal = Field(gt=0)
    take_profit_1: Decimal = Field(gt=0)
    take_profit_2: Decimal | None = Field(default=None, gt=0)
    take_profit_3: Decimal | None = Field(default=None, gt=0)
    tp_allocations: tuple[float, float, float] = (0.30, 0.40, 0.30)
    step_size: Decimal = Field(default=Decimal("0.001"), gt=0)
    min_qty: Decimal = Field(default=Decimal("0.001"), gt=0)
    max_qty: Decimal = Field(default=Decimal("1000"), gt=0)
    min_notional: Decimal = Field(default=Decimal("50"), ge=0)
    contract_multiplier: Decimal = Field(default=Decimal("1"), gt=0)
    max_leverage: int = Field(default=5, ge=1, le=125)
    fee_bps_rt: Decimal = Field(default=Decimal("10"), ge=0)
    slippage_bps_rt: Decimal = Field(default=Decimal("4"), ge=0)
    funding_bps_est: Decimal = Field(default=Decimal("1"), ge=0)
    calibrated_win_probability: float | None = Field(default=None, ge=0.0, le=1.0)
    expected_net_return: float | None = None
    min_reward_risk: float = Field(default=1.80, ge=0.1)


def compute_drawdown_throttle(current_drawdown_pct: Decimal) -> Decimal:
    """Progressive drawdown-based risk reduction (never increases risk after losses)."""
    dd = float(current_drawdown_pct)
    if dd >= 20.0:
        return Decimal("0")
    if dd >= 10.0:
        return Decimal("0.25")
    if dd >= 5.0:
        return Decimal("0.50")
    return Decimal("1.00")


def _reconcile_tp_quantities(total_qty: Decimal, step_size: Decimal, allocations: tuple[float, float, float]) -> tuple[Decimal, Decimal, Decimal]:
    if total_qty <= 0 or step_size <= 0:
        return (Decimal("0"), Decimal("0"), Decimal("0"))
    w_sum = sum(allocations)
    if w_sum <= 0:
        return (total_qty, Decimal("0"), Decimal("0"))
    q1 = ((total_qty * _dec(allocations[0] / w_sum)) / step_size).to_integral_value(rounding=ROUND_DOWN) * step_size
    q2 = ((total_qty * _dec(allocations[1] / w_sum)) / step_size).to_integral_value(rounding=ROUND_DOWN) * step_size
    q3 = total_qty - q1 - q2
    return (q1, q2, max(Decimal("0"), q3))


def calculate_personalized_sizing(req: SizingPreviewRequest) -> dict[str, Any]:
    """Compute exact capital-aware position sizing contract (non-executing)."""
    now_utc = datetime.now(UTC).isoformat()
    dir_norm = "LONG" if req.direction in ("LONG", "BUY") else "SHORT"
    reasons: list[str] = []

    tp2 = req.take_profit_2 or req.take_profit_1
    tp3 = req.take_profit_3 or tp2

    # 1. Stop & TP geometry validation
    if dir_norm == "LONG":
        if req.stop_loss >= req.entry_price:
            reasons.append("INVALID_LONG_STOP_GE_ENTRY")
        if req.take_profit_1 <= req.entry_price:
            reasons.append("INVALID_LONG_TP_LE_ENTRY")
    else:
        if req.stop_loss <= req.entry_price:
            reasons.append("INVALID_SHORT_STOP_LE_ENTRY")
        if req.take_profit_1 >= req.entry_price:
            reasons.append("INVALID_SHORT_TP_GE_ENTRY")

    if req.equity <= 0:
        reasons.append("ZERO_OR_NEGATIVE_EQUITY")
    if req.available_margin <= 0:
        reasons.append("ZERO_AVAILABLE_MARGIN")

    # 2. Effective risk budget (strictest applicable limit + drawdown throttle)
    capital = min(req.balance, req.equity)
    throttle = compute_drawdown_throttle(req.current_drawdown_pct)
    base_risk_budget = capital * (req.risk_per_trade_pct / Decimal("100")) * throttle
    candidates = [base_risk_budget]
    if req.remaining_daily_risk_usd is not None:
        if req.remaining_daily_risk_usd <= 0:
            reasons.append("DAILY_RISK_EXHAUSTED")
        candidates.append(req.remaining_daily_risk_usd)
    if req.remaining_weekly_risk_usd is not None:
        if req.remaining_weekly_risk_usd <= 0:
            reasons.append("WEEKLY_RISK_EXHAUSTED")
        candidates.append(req.remaining_weekly_risk_usd)
    if req.remaining_portfolio_risk_usd is not None:
        if req.remaining_portfolio_risk_usd <= 0:
            reasons.append("PORTFOLIO_RISK_EXHAUSTED")
        candidates.append(req.remaining_portfolio_risk_usd)
    if throttle == 0:
        reasons.append("CAPITAL_PRESERVATION_DRAWDOWN_LOCK")

    eff_risk_budget = max(Decimal("0"), min(candidates))

    sl_dist = abs(req.entry_price - req.stop_loss)
    cost_bps = req.fee_bps_rt + req.slippage_bps_rt + req.funding_bps_est
    cost_per_unit = req.entry_price * req.contract_multiplier * (cost_bps / Decimal("10000"))
    loss_per_unit = (sl_dist * req.contract_multiplier) + cost_per_unit

    # Minimum required capital to satisfy min_qty & min_notional without exceeding risk_per_trade_pct
    min_qty_for_notional = (
        (req.min_notional / (req.entry_price * req.contract_multiplier) / req.step_size).to_integral_value(rounding="ROUND_CEILING") * req.step_size
        if req.min_notional > 0
        else req.min_qty
    )
    eff_min_qty = max(req.min_qty, min_qty_for_notional)
    min_loss_usd = eff_min_qty * loss_per_unit
    min_cap_for_risk = (
        min_loss_usd / (req.risk_per_trade_pct / Decimal("100"))
        if req.risk_per_trade_pct > 0
        else Decimal("0")
    )
    min_cap_for_margin = (eff_min_qty * req.entry_price * req.contract_multiplier) / Decimal(req.max_leverage)
    minimum_required_capital = max(min_cap_for_risk, min_cap_for_margin)

    # 3. Weighted reward & net R:R
    w1, w2, w3 = req.tp_allocations
    w_sum = sum(req.tp_allocations) or 1.0
    tp_weighted_dist = (
        abs(req.take_profit_1 - req.entry_price) * _dec(w1 / w_sum)
        + abs(tp2 - req.entry_price) * _dec(w2 / w_sum)
        + abs(tp3 - req.entry_price) * _dec(w3 / w_sum)
    )
    gain_per_unit = (tp_weighted_dist * req.contract_multiplier) - cost_per_unit
    net_rr = float(gain_per_unit / loss_per_unit) if loss_per_unit > 0 else 0.0
    if net_rr < req.min_reward_risk:
        reasons.append(f"NET_RR_BELOW_MIN_{req.min_reward_risk:.2f}")

    # 4. Exact conservative quantity sizing (round DOWN, never UP)
    qty = Decimal("0")
    if not reasons and loss_per_unit > 0 and eff_risk_budget > 0:
        raw_qty = eff_risk_budget / loss_per_unit
        qty_by_risk = (raw_qty / req.step_size).to_integral_value(rounding=ROUND_DOWN) * req.step_size
        max_notional_by_margin = req.available_margin * Decimal(req.max_leverage)
        qty_by_margin = ((max_notional_by_margin / (req.entry_price * req.contract_multiplier)) / req.step_size).to_integral_value(rounding=ROUND_DOWN) * req.step_size
        qty = min(qty_by_risk, qty_by_margin, req.max_qty)

        notional = qty * req.entry_price * req.contract_multiplier
        if qty < req.min_qty or (req.min_notional > 0 and notional < req.min_notional):
            reasons.append("INSUFFICIENT_CAPITAL")
            qty = Decimal("0")

    notional = qty * req.entry_price * req.contract_multiplier
    init_margin = notional / Decimal(req.max_leverage) if req.max_leverage > 0 else Decimal("0")
    est_fees = notional * (req.fee_bps_rt / Decimal("10000"))
    est_slippage = notional * (req.slippage_bps_rt / Decimal("10000"))
    est_funding = notional * (req.funding_bps_est / Decimal("10000"))
    est_loss = qty * loss_per_unit
    est_profit = qty * gain_per_unit
    risk_pct_eff = float((est_loss / capital) * Decimal("100")) if (capital > 0 and est_loss > 0) else 0.0
    q1, q2, q3 = _reconcile_tp_quantities(qty, req.step_size, req.tp_allocations)

    if "INSUFFICIENT_CAPITAL" in reasons:
        qual_status = "INSUFFICIENT_CAPITAL"
    elif reasons:
        qual_status = "REJECTED"
    else:
        qual_status = "PLANNING_ONLY_SIZED"

    return {
        "engine_version": MONEY_MGMT_VERSION,
        "account_profile_id": req.account_profile_id,
        "account_source": req.account_source,
        "account_currency": req.account_currency,
        "balance": _q8(req.balance),
        "equity": _q8(req.equity),
        "available_margin": _q8(req.available_margin),
        "symbol": req.symbol.upper(),
        "venue": req.venue.upper(),
        "direction": dir_norm,
        "timeframe": req.timeframe.upper(),
        "entry_price": _q8(req.entry_price),
        "stop_loss": _q8(req.stop_loss),
        "take_profit_1": _q8(req.take_profit_1),
        "take_profit_2": _q8(tp2),
        "take_profit_3": _q8(tp3),
        "quantity": _q8(qty),
        "lot_size": _q8(qty) if req.venue.upper() == "MT5" else None,
        "tp_quantities": {"tp1": _q8(q1), "tp2": _q8(q2), "tp3": _q8(q3)},
        "position_notional": _q8(notional),
        "estimated_initial_margin": _q8(init_margin),
        "estimated_fees": _q8(est_fees),
        "estimated_funding": _q8(est_funding),
        "estimated_slippage": _q8(est_slippage),
        "estimated_loss_at_sl": _q8(est_loss),
        "estimated_profit_at_tp": _q8(est_profit),
        "effective_risk_budget": _q8(eff_risk_budget),
        "drawdown_throttle": str(throttle),
        "net_reward_risk": round(net_rr, 3),
        "risk_percentage": round(risk_pct_eff, 4),
        "remaining_daily_risk": _q8(req.remaining_daily_risk_usd) if req.remaining_daily_risk_usd is not None else None,
        "remaining_portfolio_risk": _q8(req.remaining_portfolio_risk_usd) if req.remaining_portfolio_risk_usd is not None else None,
        "minimum_required_capital": _q8(minimum_required_capital),
        "calibrated_win_probability": req.calibrated_win_probability,
        "expected_net_return": req.expected_net_return,
        "qualification_status": qual_status,
        "execution_allowed": False,
        "rejection_reasons": reasons,
        "market_data_timestamp": now_utc,
        "account_snapshot_timestamp": now_utc,
    }


def evaluate_win_rate_milestones(
    *,
    resolved_trades: int,
    wins: int,
    losses: int,
    expectancy_r: float | None,
    cost_2x_expectancy_r: float | None = None,
    min_independent_events: int = 100,
) -> list[dict[str, Any]]:
    wr = (wins / resolved_trades * 100.0) if resolved_trades > 0 else None
    out: list[dict[str, Any]] = []
    for target in MILESTONES:
        achieved = (
            wr is not None
            and wr >= target
            and resolved_trades >= min_independent_events
            and (expectancy_r is not None and expectancy_r > 0.0)
            and (cost_2x_expectancy_r is not None and cost_2x_expectancy_r > 0.0)
        )
        out.append(
            {
                "milestone_pct": target,
                "observed_win_rate_pct": round(wr, 2) if wr is not None else None,
                "resolved_trades": resolved_trades,
                "min_required_events": min_independent_events,
                "gap_pct": round(target - wr, 2) if wr is not None else target,
                "status": "RESEARCH_VALIDATED" if achieved else "TARGET_NOT_ACHIEVED",
            }
        )
    return out


def monte_carlo_capital_survival(
    net_rs: list[float],
    *,
    initial_capital: float = 1000.0,
    risk_per_trade_pct: float = 0.5,
    ruin_dd_pct: float = 30.0,
    block_size: int = 5,
    iterations: int = 500,
    seed: int = 22,
) -> dict[str, Any]:
    """Dependence-aware block bootstrap equity survival simulation."""
    n = len(net_rs)
    if n < 10 or initial_capital <= 0:
        return {"status": "INSUFFICIENT_DATA", "n_trades": n}
    arr = np.asarray(net_rs, dtype=np.float64)
    rng = random.Random(seed)
    bs = max(1, min(int(block_size), n))
    n_blocks = math.ceil(n / bs)
    f = risk_per_trade_pct / 100.0
    terminals = np.empty(iterations, dtype=np.float64)
    max_dds = np.empty(iterations, dtype=np.float64)
    ruined = 0

    for s in range(iterations):
        eq = initial_capital
        peak = eq
        worst_dd = 0.0
        pos = 0
        for _ in range(n_blocks):
            start = rng.randrange(n)
            for b in range(bs):
                if pos >= n:
                    break
                r = float(arr[(start + b) % n])
                eq = max(0.0, eq * (1.0 + f * r))
                if eq > peak:
                    peak = eq
                dd_pct = ((peak - eq) / peak * 100.0) if peak > 0 else 100.0
                if dd_pct > worst_dd:
                    worst_dd = dd_pct
                pos += 1
        terminals[s] = eq
        max_dds[s] = worst_dd
        if worst_dd >= ruin_dd_pct:
            ruined += 1

    return {
        "status": "COMPLETED",
        "method": "circular_block_bootstrap",
        "initial_capital": initial_capital,
        "risk_per_trade_pct": risk_per_trade_pct,
        "ruin_dd_pct_threshold": ruin_dd_pct,
        "n_trades": n,
        "iterations": iterations,
        "seed": seed,
        "terminal_p05": round(float(np.percentile(terminals, 5)), 2),
        "terminal_p50": round(float(np.percentile(terminals, 50)), 2),
        "terminal_p95": round(float(np.percentile(terminals, 95)), 2),
        "max_dd_pct_p50": round(float(np.percentile(max_dds, 50)), 2),
        "max_dd_pct_p95": round(float(np.percentile(max_dds, 95)), 2),
        "survival_prob_pct": round((1.0 - ruined / iterations) * 100.0, 2),
        "prob_hit_ruin_dd_pct": round((ruined / iterations) * 100.0, 2),
    }


def build_moti_money_summary(
    *,
    sizing: dict[str, Any] | None,
    resolved_trades: int,
    win_rate_pct: float | None,
) -> str:
    if sizing is None:
        return (
            f"Hi Vishesh! Your latest exploratory shadow log has {resolved_trades} resolved trades "
            f"at {win_rate_pct}% win rate. The 60%, 70%, and 80% milestones are TARGET_NOT_ACHIEVED. "
            f"Provide a balance, entry, and stop loss to preview a non-executing position size."
        )
    if sizing["qualification_status"] == "INSUFFICIENT_CAPITAL":
        return (
            f"Hi Vishesh! Your balance of {sizing['balance']} {sizing['account_currency']} is insufficient "
            f"for {sizing['symbol']} within your configured risk limit. "
            f"Minimum required capital is {sizing['minimum_required_capital']} {sizing['account_currency']}. "
            f"Execution remains disabled."
        )
    return (
        f"Hi Vishesh! For {sizing['symbol']} ({sizing['direction']}) with balance {sizing['balance']} {sizing['account_currency']}, "
        f"safe planning quantity is {sizing['quantity']}, estimated SL loss is {sizing['estimated_loss_at_sl']} {sizing['account_currency']}, "
        f"initial margin is {sizing['estimated_initial_margin']}, and net R:R is {sizing['net_reward_risk']}. "
        f"Planning only — execution remains disabled."
    )

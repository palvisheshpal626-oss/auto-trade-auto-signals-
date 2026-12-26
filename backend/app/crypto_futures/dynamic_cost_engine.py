"""Dynamic Economic Cost Engine (pure Decimal, zero double-counting).

Computes trade-specific costs for LONG/SHORT perpetual futures:
- Entry & exit fees (maker or taker bps per side)
- Bid-ask half-spread on entry/exit (market orders only; 0 for resting limit orders)
- Entry & stop-exit slippage bps (market/stop orders)
- Signed funding over expected holding period (negative = credit, positive = cost)

Outputs separate net reward (at TP), net risk (at SL), net R:R, break-even win prob,
and expected net value (None if calibrated probability is unavailable).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

MIN_NET_REWARD_RISK = Decimal("1.80")
_BPS = Decimal("10000")


@dataclass(frozen=True)
class TradeCostInput:
    direction: str  # "LONG" | "SHORT"
    entry_price: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    entry_fee_bps: Decimal = Decimal("5.0")       # taker default
    tp_exit_fee_bps: Decimal = Decimal("2.0")     # maker TP default
    sl_exit_fee_bps: Decimal = Decimal("5.0")     # taker SL default
    spread_bps: Decimal = Decimal("1.0")          # full bid-ask spread in bps
    entry_slippage_bps: Decimal = Decimal("2.0")
    sl_slippage_bps: Decimal = Decimal("4.0")
    funding_bps_per_8h: Decimal = Decimal("1.0")  # signed; positive = payer
    expected_hold_hours: Decimal = Decimal("24.0")
    entry_is_limit: bool = False
    validated_win_prob: Decimal | None = None


def evaluate_dynamic_trade_costs(inp: TradeCostInput) -> dict[str, Any]:
    """Calculate exact net reward/risk & break-even probability without double-counting."""
    d = inp.direction.upper()
    if d not in ("LONG", "SHORT"):
        raise ValueError(f"Unsupported direction: {inp.direction}")
    if inp.entry_price <= 0 or inp.stop_loss <= 0 or inp.take_profit <= 0:
        raise ValueError("Prices must be positive")

    if d == "LONG":
        gross_risk_pct = (inp.entry_price - inp.stop_loss) / inp.entry_price
        gross_reward_pct = (inp.take_profit - inp.entry_price) / inp.entry_price
    else:
        gross_risk_pct = (inp.stop_loss - inp.entry_price) / inp.entry_price
        gross_reward_pct = (inp.entry_price - inp.take_profit) / inp.entry_price

    if gross_risk_pct <= 0 or gross_reward_pct <= 0:
        raise ValueError("Invalid SL/TP geometry for direction")

    # Half-spread paid only when crossing the book (market entry / stop exit)
    half_spread = (inp.spread_bps / Decimal("2")) / _BPS
    entry_spread = Decimal("0") if inp.entry_is_limit else half_spread
    entry_slip = Decimal("0") if inp.entry_is_limit else (inp.entry_slippage_bps / _BPS)
    sl_spread = half_spread
    sl_slip = inp.sl_slippage_bps / _BPS

    funding_intervals = inp.expected_hold_hours / Decimal("8")
    funding_cost = (inp.funding_bps_per_8h / _BPS) * funding_intervals
    # Signed funding: LONG pays positive funding, SHORT receives positive funding
    signed_funding = funding_cost if d == "LONG" else -funding_cost

    entry_cost = (inp.entry_fee_bps / _BPS) + entry_spread + entry_slip
    tp_exit_cost = (inp.tp_exit_fee_bps / _BPS) + (Decimal("0"))  # limit TP earns maker
    sl_exit_cost = (inp.sl_exit_fee_bps / _BPS) + sl_spread + sl_slip

    total_tp_cost_pct = entry_cost + tp_exit_cost + signed_funding
    total_sl_cost_pct = entry_cost + sl_exit_cost + signed_funding

    net_reward_pct = gross_reward_pct - total_tp_cost_pct
    net_risk_pct = gross_risk_pct + total_sl_cost_pct

    gross_rr = gross_reward_pct / gross_risk_pct
    net_rr = (net_reward_pct / net_risk_pct) if net_risk_pct > 0 else Decimal("0")

    # Break-even probability: p * net_reward - (1-p) * net_risk = 0 => p = net_risk / (net_reward + net_risk)
    denom = net_reward_pct + net_risk_pct
    breakeven_prob = (net_risk_pct / denom) if (denom > 0 and net_reward_pct > 0) else Decimal("1")

    expected_net_value_r: Decimal | None = None
    if inp.validated_win_prob is not None and net_risk_pct > 0:
        p = inp.validated_win_prob
        expected_net_value_r = (p * net_rr) - (Decimal("1") - p)

    return {
        "direction": d,
        "gross_reward_pct": float(gross_reward_pct * Decimal("100")),
        "gross_risk_pct": float(gross_risk_pct * Decimal("100")),
        "gross_rr": round(float(gross_rr), 4),
        "tp_total_cost_bps": round(float(total_tp_cost_pct * _BPS), 3),
        "sl_total_cost_bps": round(float(total_sl_cost_pct * _BPS), 3),
        "signed_funding_bps": round(float(signed_funding * _BPS), 3),
        "net_reward_pct": round(float(net_reward_pct * Decimal("100")), 4),
        "net_risk_pct": round(float(net_risk_pct * Decimal("100")), 4),
        "net_rr": round(float(net_rr), 4),
        "passes_min_net_rr_1_80": bool(net_rr >= MIN_NET_REWARD_RISK and net_reward_pct > 0),
        "breakeven_win_prob": round(float(breakeven_prob), 4),
        "expected_net_value_r": round(float(expected_net_value_r), 4) if expected_net_value_r is not None else None,
        "expected_value_status": "AVAILABLE" if expected_net_value_r is not None else "CALIBRATED_PROBABILITY_UNAVAILABLE",
    }

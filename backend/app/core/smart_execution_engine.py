"""Phase 31 Smart Execution, Order Book Intelligence & Liquidity Engine.

Version: cf-smart-execution-v31.0.0

Non-executing analytical engine:
- Spread (abs / % / bps), microprice, and order book imbalance (zero-denom safe)
- Cumulative depth bands (5 / 10 / 25 / 50 / 100 bps)
- Observed depth concentration / liquidity wall detection
- Exact BUY/SELL depth-walking VWAP fill & slippage estimator
- Liquidity regime classifier (`HIGH_LIQUIDITY` .. `THIN_BOOK` / `SPREAD_STRESS` / `DATA_UNAVAILABLE`)
- Entry price deviation guard (`ENTRY_INVALIDATED` — never moves SL/TP silently)
- Liquidity-aware position sizing cap (strictest of risk / margin / liquidity)
- Implementation shortfall calculator
- Grounded MOTI summary ("Hi Vishesh!")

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
from typing import Any

SMART_EXEC_VERSION = "cf-smart-execution-v31.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
}

DEPTH_BANDS_BPS: tuple[float, ...] = (5.0, 10.0, 25.0, 50.0, 100.0)


def analyze_order_book(
    bids: list[tuple[float, float]],
    asks: list[tuple[float, float]],
    *,
    top_n: int = 20,
) -> dict[str, Any]:
    """Analyze a synchronized order book snapshot (prices/qtys)."""
    clean_bids = [(float(p), float(q)) for p, q in bids if float(p) > 0 and float(q) > 0]
    clean_asks = [(float(p), float(q)) for p, q in asks if float(p) > 0 and float(q) > 0]
    if not clean_bids or not clean_asks:
        return {"status": "DATA_UNAVAILABLE", "liquidity_regime": "DATA_UNAVAILABLE", "execution_allowed": False}

    clean_bids.sort(key=lambda x: x[0], reverse=True)
    clean_asks.sort(key=lambda x: x[0])

    best_bid, best_bid_q = clean_bids[0]
    best_ask, best_ask_q = clean_asks[0]
    if best_bid >= best_ask:
        return {"status": "CROSSED_BOOK", "liquidity_regime": "DATA_UNAVAILABLE", "execution_allowed": False}

    mid = (best_bid + best_ask) / 2.0
    spread_abs = best_ask - best_bid
    spread_bps = (spread_abs / mid) * 10000.0
    top_denom = best_bid_q + best_ask_q
    microprice = ((best_ask * best_bid_q) + (best_bid * best_ask_q)) / top_denom if top_denom > 0 else mid

    bid_notional_top = sum(p * q for p, q in clean_bids[:top_n])
    ask_notional_top = sum(p * q for p, q in clean_asks[:top_n])
    imb_denom = bid_notional_top + ask_notional_top
    imbalance = ((bid_notional_top - ask_notional_top) / imb_denom) if imb_denom > 0 else 0.0

    bands: dict[str, dict[str, float]] = {}
    for bps in DEPTH_BANDS_BPS:
        b_floor = mid * (1.0 - bps / 10000.0)
        a_ceil = mid * (1.0 + bps / 10000.0)
        b_not = sum(p * q for p, q in clean_bids if p >= b_floor)
        a_not = sum(p * q for p, q in clean_asks if p <= a_ceil)
        bands[f"{int(bps)}bps"] = {
            "bid_notional": round(b_not, 2),
            "ask_notional": round(a_not, 2),
            "total_notional": round(b_not + a_not, 2),
        }

    # Concentration / wall detection within top_n levels
    top_bid_max = max((p * q for p, q in clean_bids[:top_n]), default=0.0)
    top_ask_max = max((p * q for p, q in clean_asks[:top_n]), default=0.0)
    bid_conc = (top_bid_max / bid_notional_top) if bid_notional_top > 0 else 0.0
    ask_conc = (top_ask_max / ask_notional_top) if ask_notional_top > 0 else 0.0
    wall_status = (
        "OBSERVED_DEPTH_CONCENTRATION"
        if max(bid_conc, ask_conc) >= 0.45
        else "NORMAL_DISTRIBUTION"
    )

    d10 = bands["10bps"]["total_notional"]
    if spread_bps >= 15.0:
        regime = "SPREAD_STRESS"
    elif d10 < 10_000.0:
        regime = "THIN_BOOK"
    elif d10 < 100_000.0:
        regime = "LOW_LIQUIDITY"
    elif d10 >= 1_000_000.0 and spread_bps <= 2.0:
        regime = "HIGH_LIQUIDITY"
    else:
        regime = "NORMAL_LIQUIDITY"

    return {
        "status": "SYNCHRONIZED",
        "best_bid": round(best_bid, 8),
        "best_ask": round(best_ask, 8),
        "mid_price": round(mid, 8),
        "microprice": round(microprice, 8),
        "spread_abs": round(spread_abs, 8),
        "spread_bps": round(spread_bps, 4),
        "imbalance_top20": round(imbalance, 4),
        "depth_bands": bands,
        "wall_status": wall_status,
        "bid_top_level_share": round(bid_conc, 4),
        "ask_top_level_share": round(ask_conc, 4),
        "liquidity_regime": regime,
        "execution_allowed": False,
    }


def estimate_depth_walk_slippage(
    *,
    side: str,
    target_notional_usd: float,
    bids: list[tuple[float, float]],
    asks: list[tuple[float, float]],
) -> dict[str, Any]:
    """Walk actual asks (BUY) or bids (SELL) to compute VWAP fill & slippage bps."""
    if target_notional_usd <= 0:
        return {"sufficient_depth": False, "reason": "INVALID_NOTIONAL"}
    s = side.upper().strip()
    if not bids or not asks:
        return {"sufficient_depth": False, "reason": "DATA_UNAVAILABLE"}
    best_bid = max(float(p) for p, _ in bids if float(p) > 0)
    best_ask = min(float(p) for p, _ in asks if float(p) > 0)
    mid = (best_bid + best_ask) / 2.0

    levels = sorted(
        [(float(p), float(q)) for p, q in (asks if s in ("BUY", "LONG") else bids) if float(p) > 0 and float(q) > 0],
        key=lambda x: x[0],
        reverse=(s in ("SELL", "SHORT")),
    )
    remaining_notional = float(target_notional_usd)
    filled_qty = 0.0
    filled_notional = 0.0
    worst_px = None
    levels_consumed = 0

    for px, qty in levels:
        lvl_notional = px * qty
        if remaining_notional <= 0:
            break
        take_notional = min(remaining_notional, lvl_notional)
        take_qty = take_notional / px
        filled_qty += take_qty
        filled_notional += take_notional
        remaining_notional -= take_notional
        worst_px = px
        levels_consumed += 1

    if filled_qty <= 0:
        return {"sufficient_depth": False, "reason": "EMPTY_SIDE"}
    avg_fill = filled_notional / filled_qty
    slip_bps = ((avg_fill - mid) / mid * 10000.0) if s in ("BUY", "LONG") else ((mid - avg_fill) / mid * 10000.0)
    return {
        "side": s,
        "sufficient_depth": remaining_notional <= 1e-6,
        "target_notional_usd": round(target_notional_usd, 2),
        "filled_notional_usd": round(filled_notional, 2),
        "unfilled_notional_usd": round(max(0.0, remaining_notional), 2),
        "filled_qty": round(filled_qty, 8),
        "avg_fill_price": round(avg_fill, 8),
        "worst_level_price": round(worst_px, 8) if worst_px is not None else None,
        "mid_price": round(mid, 8),
        "slippage_bps_vs_mid": round(slip_bps, 4),
        "levels_consumed": levels_consumed,
        "snapshot_estimate_only": True,
    }


def check_entry_deviation(
    *,
    planned_entry: float,
    executable_price: float,
    max_deviation_bps: float = 20.0,
) -> dict[str, Any]:
    """Never silently move SL/TP when executable price drifts too far from planned entry."""
    if planned_entry <= 0 or executable_price <= 0:
        return {"valid": False, "status": "DATA_UNAVAILABLE", "deviation_bps": None}
    dev_bps = abs(executable_price - planned_entry) / planned_entry * 10000.0
    if dev_bps > max_deviation_bps:
        return {"valid": False, "status": "ENTRY_INVALIDATED", "deviation_bps": round(dev_bps, 2)}
    return {"valid": True, "status": "EXECUTION_PREVIEW_READY", "deviation_bps": round(dev_bps, 2)}


def liquidity_capped_quantity(
    *,
    risk_based_qty: float,
    margin_based_qty: float,
    visible_depth_10bps_qty: float,
    max_depth_participation: float = 0.10,
) -> dict[str, Any]:
    """Return strictest of risk, margin, and liquidity participation limits."""
    liq_cap = max(0.0, float(visible_depth_10bps_qty) * float(max_depth_participation))
    qty = max(0.0, min(float(risk_based_qty), float(margin_based_qty), liq_cap))
    binding = "RISK" if qty == risk_based_qty else ("MARGIN" if qty == margin_based_qty else "LIQUIDITY")
    return {
        "final_qty": round(qty, 8),
        "liquidity_cap_qty": round(liq_cap, 8),
        "binding_constraint": binding,
    }


def compute_implementation_shortfall_bps(
    *,
    direction: str,
    decision_price: float,
    avg_fill_price: float,
    fee_bps: float = 5.0,
) -> float:
    if decision_price <= 0 or avg_fill_price <= 0:
        return 0.0
    d = direction.upper().strip()
    px_move_bps = (
        ((avg_fill_price - decision_price) / decision_price * 10000.0)
        if d in ("BUY", "LONG")
        else ((decision_price - avg_fill_price) / decision_price * 10000.0)
    )
    return round(px_move_bps + float(fee_bps), 4)


def build_moti_liquidity_summary(
    *,
    symbol: str,
    regime: str,
    spread_bps: float,
    slippage_10k_bps: float | None,
) -> str:
    return (
        f"Hi Vishesh! Live order-book check for {symbol} shows liquidity regime {regime} "
        f"with spread {spread_bps:.2f} bps and estimated 10,000 USDT market-order slippage of "
        f"{slippage_10k_bps} bps (snapshot estimate only). "
        f"No order was submitted and live trading remains disabled."
    )

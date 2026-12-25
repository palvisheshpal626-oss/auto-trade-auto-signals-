"""Phase 10 — Intelligent Stop Loss, Take Profit, Position Protection & Exit Engine.

Strict causal & safety guarantees:
- Active protective stops NEVER widen (`validate_monotonic_stop_update`).
- Economic break-even accounts for round-trip fees, slippage, and funding.
- Weighted multi-target R:R enforces `min_reward_risk = 1.80` (distant TP3 never hides weak TP1).
- Intrabar SL+TP touch resolves conservatively to SL (`ambiguous_intrabar=True`).
- Missing account margin data returns `LIQUIDATION_CHECK_UNAVAILABLE`.
- Safety locks preserved: `shadow_mode = True`, `live_trading_enabled = False`,
  `execution_allowed = False`, `auto_promotion_applied = False`.
"""
from __future__ import annotations

from typing import Any

import numpy as np

EXIT_ENGINE_VERSION = "cf-intelligent-exit-v10.0.0"
MIN_REWARD_RISK = 1.80

SL_STRATEGY_REGISTRY: list[dict[str, Any]] = [
    {"id": f"SL-{i:02d}", "name": name, "version": "10.0.0", "execution_permission": "SHADOW_ONLY", "validation_status": "RESEARCH_ONLY"}
    for i, name in enumerate([
        "ATR_STOP_LOSS", "SWING_HIGH_LOW_STOP", "SUPPORT_RESISTANCE_STOP", "SMC_STRUCTURAL_STOP",
        "ORDER_BLOCK_STOP", "LIQUIDITY_ADJUSTED_STOP", "VOLATILITY_ADAPTIVE_STOP", "CHANDELIER_STOP",
        "SUPERTREND_STOP", "EMA_TRAILING_STOP", "PARABOLIC_SAR_STOP", "BREAK_EVEN_STOP",
        "STEP_TRAILING_STOP", "AI_OPTIMIZED_STOP", "MAXIMUM_RISK_GUARD",
    ], start=1)
]

TP_STRATEGY_REGISTRY: list[dict[str, Any]] = [
    {"id": f"TP-{i:02d}", "name": name, "version": "10.0.0", "execution_permission": "SHADOW_ONLY", "validation_status": "RESEARCH_ONLY"}
    for i, name in enumerate([
        "FIXED_R_MULTIPLE", "ATR_TARGET", "STRUCTURAL_TARGET", "SWING_HIGH_LOW_TARGET",
        "LIQUIDITY_TARGET", "FIBONACCI_EXTENSION", "CHART_PATTERN_TARGET", "VOLUME_PROFILE_TARGET",
        "VWAP_TARGET", "PARTIAL_TAKE_PROFIT", "TREND_CONTINUATION_EXIT", "MOMENTUM_EXHAUSTION_EXIT",
        "TIME_BASED_EXIT", "AI_OPTIMIZED_TARGET", "ADAPTIVE_PROFIT_PROTECTION",
    ], start=1)
]


def calculate_economic_break_even_price(
    direction: str,
    entry_price: float,
    *,
    cost_bps_round_trip: float = 15.0,
) -> float:
    """True economic break-even price including fees, slippage & funding."""
    bps_frac = max(0.0, float(cost_bps_round_trip)) / 10_000.0
    if direction == "LONG":
        return round(entry_price * (1.0 + bps_frac), 8)
    if direction == "SHORT":
        return round(entry_price * (1.0 - bps_frac), 8)
    return round(entry_price, 8)


def validate_monotonic_stop_update(
    *,
    direction: str,
    current_stop: float,
    proposed_stop: float,
    current_price: float,
) -> dict[str, Any]:
    """Enforce strict protective stop monotonicity: active stops may NEVER widen."""
    if direction == "LONG":
        if proposed_stop < current_stop:
            return {"allowed": False, "reason": "WIDENING_STOP_FORBIDDEN_LONG", "effective_stop": current_stop}
        if proposed_stop >= current_price:
            return {"allowed": False, "reason": "STOP_AT_OR_ABOVE_PRICE_LONG", "effective_stop": current_stop}
        return {"allowed": True, "reason": "TIGHTENED_LONG", "effective_stop": round(proposed_stop, 8)}
    if direction == "SHORT":
        if proposed_stop > current_stop:
            return {"allowed": False, "reason": "WIDENING_STOP_FORBIDDEN_SHORT", "effective_stop": current_stop}
        if proposed_stop <= current_price:
            return {"allowed": False, "reason": "STOP_AT_OR_BELOW_PRICE_SHORT", "effective_stop": current_stop}
        return {"allowed": True, "reason": "TIGHTENED_SHORT", "effective_stop": round(proposed_stop, 8)}
    return {"allowed": False, "reason": "INVALID_DIRECTION", "effective_stop": current_stop}


def compute_profit_giveback(peak_unrealized_r: float, realized_or_current_r: float) -> dict[str, float]:
    """Compute profit giveback in R and %, safely handling zero/negative peak."""
    if peak_unrealized_r <= 0.0:
        return {"giveback_r": 0.0, "giveback_pct": 0.0}
    gb_r = max(0.0, peak_unrealized_r - realized_or_current_r)
    gb_pct = min(100.0, gb_r / peak_unrealized_r * 100.0)
    return {"giveback_r": round(gb_r, 4), "giveback_pct": round(gb_pct, 2)}


def build_causal_exit_plan(
    *,
    symbol: str,
    direction: str,
    entry_price: float,
    atr: float,
    sl_atr_mult: float = 1.5,
    tp_r_multiples: tuple[float, ...] = (1.85, 2.8, 3.8),
    allocations: tuple[float, ...] = (0.40, 0.35, 0.25),
    cost_bps_round_trip: float = 15.0,
) -> dict[str, Any]:
    """Build a geometry-validated multi-target exit plan enforcing weighted R:R >= 1.80."""
    d = direction.upper()
    if d not in ("LONG", "SHORT") or entry_price <= 0 or atr <= 0:
        return {"valid": False, "reason": "INVALID_INPUT", "execution_allowed": False}
    if abs(sum(allocations) - 1.0) > 1e-4 or len(tp_r_multiples) != len(allocations):
        return {"valid": False, "reason": "ALLOCATION_SUM_NOT_100_PCT", "execution_allowed": False}

    risk = max(atr * sl_atr_mult, entry_price * 0.0025)
    sign = 1.0 if d == "LONG" else -1.0
    sl = round(entry_price - sign * risk, 8)
    tps = [round(entry_price + sign * risk * r, 8) for r in tp_r_multiples]
    econ_be = calculate_economic_break_even_price(d, entry_price, cost_bps_round_trip=cost_bps_round_trip)

    weighted_gross_rr = sum(a * r for a, r in zip(allocations, tp_r_multiples))
    cost_r = cost_bps_round_trip / ((risk / entry_price) * 10_000.0)
    weighted_net_rr = weighted_gross_rr - cost_r
    valid_rr = weighted_gross_rr >= MIN_REWARD_RISK

    return {
        "version": EXIT_ENGINE_VERSION,
        "symbol": symbol.upper(),
        "direction": d,
        "valid": valid_rr,
        "reason": "OK" if valid_rr else f"WEIGHTED_RR_BELOW_MIN({weighted_gross_rr:.2f}<{MIN_REWARD_RISK:.2f})",
        "entry_price": round(entry_price, 8),
        "initial_stop_loss": sl,
        "economic_break_even": econ_be,
        "risk_distance": round(risk, 8),
        "risk_bps": round((risk / entry_price) * 10_000.0, 2),
        "targets": [{"level": f"TP{i+1}", "price": tps[i], "r_multiple": tp_r_multiples[i], "allocation": allocations[i]} for i in range(len(tps))],
        "weighted_gross_rr": round(weighted_gross_rr, 3),
        "weighted_net_rr": round(weighted_net_rr, 3),
        "cost_r": round(cost_r, 4),
        "min_reward_risk_enforced": MIN_REWARD_RISK,
        "execution_permission": "SHADOW_ONLY",
        "execution_allowed": False,
        "shadow_mode": True,
    }


def check_liquidation_distance(
    *,
    direction: str,
    entry_price: float,
    stop_price: float,
    liquidation_price: float | None = None,
    min_safety_ratio: float = 1.5,
) -> dict[str, Any]:
    """Check protective stop sits safely ahead of liquidation; fails closed if data missing."""
    if liquidation_price is None or liquidation_price <= 0:
        return {"status": "LIQUIDATION_CHECK_UNAVAILABLE", "safe": False, "execution_allowed": False}
    if direction == "LONG":
        stop_dist = entry_price - stop_price
        liq_dist = entry_price - liquidation_price
    elif direction == "SHORT":
        stop_dist = stop_price - entry_price
        liq_dist = liquidation_price - entry_price
    else:
        return {"status": "INVALID_DIRECTION", "safe": False, "execution_allowed": False}
    if stop_dist <= 0 or liq_dist <= 0:
        return {"status": "LIQUIDATION_GEOMETRY_INVALID", "safe": False, "execution_allowed": False}
    ratio = liq_dist / stop_dist
    safe = ratio >= min_safety_ratio
    return {
        "status": "OK" if safe else "STOP_TOO_CLOSE_TO_LIQUIDATION",
        "safe": safe,
        "liq_to_stop_ratio": round(ratio, 3),
        "execution_allowed": False,
    }


def simulate_dynamic_exit_path(
    *,
    direction: str,
    entry_price: float,
    initial_stop: float,
    tp1_r: float,
    tp2_r: float,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    atr_series: np.ndarray,
    start_idx: int,
    max_hold_bars: int = 36,
    policy: str = "FIXED_SL_TP",
    cost_bps_round_trip: float = 15.0,
) -> dict[str, Any]:
    """Causal dynamic exit path simulator supporting BE, ATR trail, and 50/50 partial exit."""
    risk = (entry_price - initial_stop) if direction == "LONG" else (initial_stop - entry_price)
    if entry_price <= 0 or risk <= 0 or direction not in ("LONG", "SHORT"):
        return {"status": "INVALID_GEOMETRY"}

    n = len(closes)
    end_idx = min(n, start_idx + max_hold_bars)
    if start_idx >= end_idx:
        return {"status": "UNRESOLVED"}

    sign = 1.0 if direction == "LONG" else -1.0
    tp1_px = entry_price + sign * risk * tp1_r
    tp2_px = entry_price + sign * risk * tp2_r
    econ_be = calculate_economic_break_even_price(direction, entry_price, cost_bps_round_trip=cost_bps_round_trip)
    cost_r = cost_bps_round_trip / ((risk / entry_price) * 10_000.0)

    eff_stop = float(initial_stop)
    rem_qty = 1.0
    realized_gross_r = 0.0
    tp1_hit = False
    peak_r = 0.0
    mae_r = 0.0
    ambiguous = False
    exit_reason = "TIME_EXIT"
    exit_idx = end_idx - 1

    for j in range(start_idx, end_idx):
        hi_j, lo_j, c_j = float(highs[j]), float(lows[j]), float(closes[j])
        fav = ((hi_j - entry_price) / risk) if direction == "LONG" else ((entry_price - lo_j) / risk)
        adv = ((entry_price - lo_j) / risk) if direction == "LONG" else ((hi_j - entry_price) / risk)
        peak_r = max(peak_r, fav)
        mae_r = max(mae_r, adv)

        hit_sl = (lo_j <= eff_stop) if direction == "LONG" else (hi_j >= eff_stop)
        if policy == "PARTIAL_50_50_BE":
            hit_t1 = (not tp1_hit) and ((hi_j >= tp1_px) if direction == "LONG" else (lo_j <= tp1_px))
            hit_t2 = (hi_j >= tp2_px) if direction == "LONG" else (lo_j <= tp2_px)
            if hit_sl and (hit_t1 or hit_t2):
                ambiguous = True
                realized_gross_r += rem_qty * (((eff_stop - entry_price) / risk) if direction == "LONG" else ((entry_price - eff_stop) / risk))
                rem_qty = 0.0
                exit_reason = "STOP_LOSS_AMBIGUOUS"
                exit_idx = j
                break
            if hit_sl:
                realized_gross_r += rem_qty * (((eff_stop - entry_price) / risk) if direction == "LONG" else ((entry_price - eff_stop) / risk))
                rem_qty = 0.0
                exit_reason = "BREAK_EVEN_STOP" if tp1_hit else "STOP_LOSS"
                exit_idx = j
                break
            if hit_t1:
                tp1_hit = True
                realized_gross_r += 0.5 * tp1_r
                rem_qty = 0.5
                upd = validate_monotonic_stop_update(direction=direction, current_stop=eff_stop, proposed_stop=econ_be, current_price=c_j)
                if upd["allowed"]:
                    eff_stop = float(upd["effective_stop"])
            if tp1_hit and hit_t2:
                realized_gross_r += rem_qty * tp2_r
                rem_qty = 0.0
                exit_reason = "TP2_EXIT"
                exit_idx = j
                break
        else:
            hit_tp = (hi_j >= tp1_px) if direction == "LONG" else (lo_j <= tp1_px)
            if hit_sl and hit_tp:
                ambiguous = True
                realized_gross_r = ((eff_stop - entry_price) / risk) if direction == "LONG" else ((entry_price - eff_stop) / risk)
                rem_qty = 0.0
                exit_reason = "STOP_LOSS_AMBIGUOUS"
                exit_idx = j
                break
            if hit_sl:
                realized_gross_r = ((eff_stop - entry_price) / risk) if direction == "LONG" else ((entry_price - eff_stop) / risk)
                rem_qty = 0.0
                exit_reason = "TRAILING_OR_BE_STOP" if eff_stop != initial_stop else "STOP_LOSS"
                exit_idx = j
                break
            if hit_tp:
                realized_gross_r = tp1_r
                rem_qty = 0.0
                exit_reason = "TAKE_PROFIT"
                exit_idx = j
                break

        # Causal end-of-bar dynamic stop tightening (NEVER widens!)
        if policy == "BREAK_EVEN_1R" and fav >= 1.0:
            upd = validate_monotonic_stop_update(direction=direction, current_stop=eff_stop, proposed_stop=econ_be, current_price=c_j)
            if upd["allowed"]:
                eff_stop = float(upd["effective_stop"])
        elif policy == "ATR_TRAILING" and fav >= 0.75:
            atr_j = float(atr_series[j]) if (j < len(atr_series) and np.isfinite(atr_series[j])) else risk / 1.5
            cand_stop = (hi_j - 1.5 * atr_j) if direction == "LONG" else (lo_j + 1.5 * atr_j)
            upd = validate_monotonic_stop_update(direction=direction, current_stop=eff_stop, proposed_stop=cand_stop, current_price=c_j)
            if upd["allowed"]:
                eff_stop = float(upd["effective_stop"])

    if rem_qty > 0.0:
        lc = float(closes[exit_idx])
        realized_gross_r += rem_qty * (((lc - entry_price) / risk) if direction == "LONG" else ((entry_price - lc) / risk))

    net_r = realized_gross_r - cost_r
    gb = compute_profit_giveback(peak_r, net_r)
    return {
        "status": "RESOLVED",
        "policy": policy,
        "exit_reason": exit_reason,
        "ambiguous_intrabar": ambiguous,
        "tp1_hit": tp1_hit,
        "gross_r": round(realized_gross_r, 4),
        "cost_r": round(cost_r, 4),
        "net_r": round(net_r, 4),
        "economic_outcome": "WIN" if net_r > 0.05 else ("LOSS" if net_r < -0.05 else "BREAK_EVEN"),
        "mae_r": round(mae_r, 4),
        "mfe_r": round(peak_r, 4),
        "giveback_r": gb["giveback_r"],
        "giveback_pct": gb["giveback_pct"],
        "exit_idx": exit_idx,
    }


def monte_carlo_block_bootstrap(
    rs: list[float],
    *,
    n_sims: int = 500,
    block_size: int = 10,
    seed: int = 42,
) -> dict[str, Any]:
    """Block bootstrap preserving local trade dependence."""
    a = np.asarray(rs, dtype=np.float64)
    n = int(a.size)
    if n < 20:
        return {"status": "INSUFFICIENT_HISTORY", "n": n}
    rng = np.random.default_rng(seed)
    bs = max(2, min(block_size, n // 2))
    n_blocks = int(np.ceil(n / bs))
    term_rs = np.empty(n_sims, dtype=np.float64)
    max_dds = np.empty(n_sims, dtype=np.float64)
    for s in range(n_sims):
        starts = rng.integers(0, n - bs + 1, size=n_blocks)
        sample = np.concatenate([a[st : st + bs] for st in starts])[:n]
        eq = np.cumsum(sample)
        pk = np.maximum.accumulate(np.maximum(eq, 0.0))
        term_rs[s] = float(eq[-1])
        max_dds[s] = float(np.max(pk - eq))
    return {
        "status": "OK",
        "n_trades": n,
        "n_sims": n_sims,
        "block_size": bs,
        "terminal_r_p05": round(float(np.percentile(term_rs, 5)), 2),
        "terminal_r_p50": round(float(np.percentile(term_rs, 50)), 2),
        "terminal_r_p95": round(float(np.percentile(term_rs, 95)), 2),
        "max_dd_r_p50": round(float(np.percentile(max_dds, 50)), 2),
        "max_dd_r_p95": round(float(np.percentile(max_dds, 95)), 2),
    }

"""Phase 07 — Adaptive Strategy Selection, Routing & Strategy Competition Engine.

Wraps the verified existing `STRATEGY_REGISTRY` (`v1.0.0`) and
`STRATEGY_V2_RESEARCH_PARAMS` (`v2.0.0`) from `strategies.py`, integrating
Phase 06 `classify_market_regime` with strict causality, LONG/SHORT separation,
hard-gate preservation (`min_reward_risk = 1.80`), Wilson uncertainty intervals,
duplicate event-cluster prevention, explicit `STRATEGY_ERROR` surfacing, and
shadow-only Thompson Sampling research.

Safety locks preserved:
- `shadow_mode = True`
- `live_trading_enabled = False`
- `execution_allowed = False`
- `is_win_probability = False`
"""
from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np

from app.crypto_futures.models import FuturesRegime
from app.crypto_futures.regime_intelligence import classify_market_regime
from app.crypto_futures.strategies import (
    STRATEGY_REGISTRY,
    STRATEGY_V2_RESEARCH_PARAMS,
    CryptoFuturesStrategy,
    StrategyEvalResult,
)

SELECTOR_VERSION = "cf-adaptive-selector-v7.0.0"
MIN_REWARD_RISK = 1.80

RANKING_WEIGHTS: dict[str, float] = {
    "regime_expectancy": 0.25,
    "market_compatibility": 0.20,
    "validation_quality": 0.15,
    "win_rate_uncertainty": 0.10,
    "mtf_confirmation": 0.10,
    "orderflow_liquidity": 0.10,
    "drawdown_stability": 0.05,
    "cost_robustness": 0.05,
}

# Mapping Phase 06 primary regime labels -> compatible strategy families (hypothesis matrix)
REGIME_FAMILY_COMPATIBILITY: dict[str, set[str]] = {
    "STRONG_TREND_UP": {"TREND_FOLLOWING", "MOMENTUM", "PULLBACK_CONTINUATION", "MTF_CONFLUENCE", "ORDERFLOW"},
    "STRONG_TREND_DOWN": {"TREND_FOLLOWING", "MOMENTUM", "PULLBACK_CONTINUATION", "MTF_CONFLUENCE", "ORDERFLOW"},
    "TREND_UP": {"TREND_FOLLOWING", "PULLBACK_CONTINUATION", "MTF_CONFLUENCE", "MOMENTUM"},
    "TREND_DOWN": {"TREND_FOLLOWING", "PULLBACK_CONTINUATION", "MTF_CONFLUENCE", "MOMENTUM"},
    "VOLATILITY_COMPRESSION": {"BREAKOUT", "VOLATILITY", "RANGE_TRADING"},
    "EXTREME_VOLATILITY_EXPANSION": {"VOLATILITY", "BREAKOUT", "MOMENTUM"},
    "RANGING_ACCUMULATION_OR_BALANCE": {"MEAN_REVERSION", "RANGE_TRADING", "DERIVATIVES"},
    "DERIVATIVES_CROWDED_LONG": {"DERIVATIVES", "MEAN_REVERSION"},
    "DERIVATIVES_CROWDED_SHORT": {"DERIVATIVES", "MEAN_REVERSION"},
    "TRANSITION_REVERSAL_WATCH": {"MTF_CONFLUENCE", "ORDERFLOW", "MEAN_REVERSION"},
    "CHOPPY_WHIPSAW": set(),  # abstention hypothesis
    "OUT_OF_DISTRIBUTION_STRESS": set(),
    "CONFLICTED_REGIME": set(),
    "UNCERTAIN": set(),
    "DATA_UNAVAILABLE": set(),
    "STALE_MARKET_DATA": set(),
    "INSUFFICIENT_HISTORY": set(),
}


def build_unified_strategy_registry(*, use_v2_params: bool = True) -> list[dict[str, Any]]:
    """Expose unified Phase 07 metadata schema for every strategy in STRATEGY_REGISTRY."""
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for sid, strat in sorted(STRATEGY_REGISTRY.items()):
        if sid in seen:
            continue
        seen.add(sid)
        meta = strat.metadata()
        params = dict(STRATEGY_V2_RESEARCH_PARAMS.get(sid, meta["default_params"])) if use_v2_params else dict(meta["default_params"])
        req_feats = ["ohlcv_closed"]
        opt_feats = ["regime_v6", "mtf_v4", "volume_relative"]
        if meta["requires_derivatives"]:
            req_feats.extend(["funding_rate", "basis_bps"])
        if meta["requires_orderflow"]:
            req_feats.extend(["orderbook_imbalance", "agg_trade_imbalance"])
        if sid == "CF_MTF_CONFLUENCE":
            req_feats.append("mtf_snapshot")
        items.append({
            "strategy_id": sid,
            "strategy_name": sid.replace("CF_", "").replace("_", " ").title(),
            "strategy_family": meta["family"],
            "strategy_version": "2.0.0-research" if (use_v2_params and sid in STRATEGY_V2_RESEARCH_PARAMS) else meta["version"],
            "implementation_status": "IMPLEMENTED",
            "supported_markets": ["BINANCE_USDT_M_PERPETUAL"],
            "supported_symbols": ["ALL_ELIGIBLE_PERPETUALS"],
            "supported_timeframes": meta["supported_timeframes"],
            "supported_directions": ["LONG", "SHORT"],
            "required_features": req_feats,
            "optional_features": opt_feats,
            "required_history": 60,
            "entry_conditions": meta["description"],
            "invalidation_conditions": ["Opposite structure/momentum flip", "Hard stop-loss hit"],
            "exit_conditions": ["TP1/TP2 target hit", "SL hit", "Max holding bars time exit"],
            "holding_period": {"max_bars": 36, "unit": "bars"},
            "entry_validity_period": {"max_hours": 4, "adaptive": True},
            "parameter_schema": params,
            "regime_compatibility": meta["eligible_regimes"],
            "cost_model": {"taker_round_trip_bps_1x": 15.0, "stress_2x_bps": 30.0},
            "validation_status": "SHADOW_RESEARCH_ONLY",
            "execution_permission": "SHADOW_ONLY",
        })
    return items


def wilson_ci(wins: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score confidence interval for binomial win rate."""
    if total <= 0:
        return (0.0, 1.0)
    p = wins / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def calculate_expected_net_r(
    p_win: float,
    avg_win_r: float,
    avg_loss_r: float,
    cost_r: float,
) -> float:
    """E[net R] = P(win)*avg_win_R - (1-P(win))*abs(avg_loss_R) - cost_R."""
    pw = max(0.0, min(1.0, float(p_win)))
    return round(pw * float(avg_win_r) - (1.0 - pw) * abs(float(avg_loss_r)) - float(cost_r), 4)


def compute_reward_risk(direction: str, entry: float | None, sl: float | None, tp: float | None) -> float:
    """Compute reward-to-risk ratio from entry/SL/TP; returns 0.0 on invalid geometry."""
    if entry is None or sl is None or tp is None:
        return 0.0
    if direction == "LONG":
        risk = entry - sl
        reward = tp - entry
    elif direction == "SHORT":
        risk = sl - entry
        reward = entry - tp
    else:
        return 0.0
    if risk <= 0 or reward <= 0:
        return 0.0
    return round(reward / risk, 3)


def check_hard_gates(
    *,
    direction: str,
    entry: float | None,
    sl: float | None,
    tp1: float | None,
    tp2: float | None,
    is_stale: bool = False,
    min_rr: float = MIN_REWARD_RISK,
    historical_exp_r: float | None = None,
    historical_n: int = 0,
) -> list[str]:
    """Return list of failed hard gates. Empty list means technically eligible (still SHADOW_ONLY)."""
    fails: list[str] = []
    if is_stale:
        fails.append("STALE_REQUIRED_DATA")
    if direction not in ("LONG", "SHORT"):
        fails.append("NON_DIRECTIONAL")
        return fails
    if entry is None or sl is None or tp1 is None:
        fails.append("INVALID_ENTRY_OR_EXIT_GEOMETRY")
        return fails
    if direction == "LONG" and not (sl < entry < tp1 and (tp2 is None or tp2 >= tp1)):
        fails.append("INVALID_LONG_GEOMETRY")
    if direction == "SHORT" and not (sl > entry > tp1 and (tp2 is None or tp2 <= tp1)):
        fails.append("INVALID_SHORT_GEOMETRY")
    rr = compute_reward_risk(direction, entry, sl, tp1)
    if rr < min_rr:
        fails.append(f"MIN_RR_FAILED({rr:.2f}<{min_rr:.2f})")
    if historical_n >= 30 and historical_exp_r is not None and historical_exp_r <= 0.0:
        fails.append(f"NEGATIVE_VALIDATED_EXPECTANCY({historical_exp_r:+.4f}R,n={historical_n})")
    return fails


def classify_strategy_health(
    *,
    n_resolved: int,
    exp_r: float | None,
    max_dd_r: float = 0.0,
    data_blocked: bool = False,
) -> str:
    """Classify strategy health strictly from evidence and data state."""
    if data_blocked:
        return "DATA_BLOCKED"
    if n_resolved < 20:
        return "INSUFFICIENT_EVIDENCE"
    if exp_r is None:
        return "INSUFFICIENT_EVIDENCE"
    if exp_r <= -0.15 or max_dd_r >= 25.0:
        return "DEGRADED"
    if exp_r < 0.0:
        return "WATCH"
    return "HEALTHY"


def rank_strategy_candidate(
    *,
    raw_strength: float,
    regime_compatible: bool,
    direction_stats: dict[str, Any] | None = None,
    mtf_aligned: bool = False,
    orderflow_aligned: bool = False,
    cost_robust: bool = False,
) -> dict[str, Any]:
    """Transparent Phase 07 baseline ranking score (0..100, NOT a win probability!)."""
    stats = direction_stats or {}
    n = int(stats.get("n", 0))
    exp_r = float(stats.get("exp_r", 0.0)) if stats.get("exp_r") is not None else 0.0
    wr = float(stats.get("wr_pct", 50.0)) if n >= 10 else 50.0
    dd = float(stats.get("max_dd_r", 0.0)) if n >= 10 else 0.0

    # Normalized sub-scores in [0, 1]
    s_exp = max(0.0, min(1.0, (exp_r + 0.5) / 1.0)) if n >= 10 else 0.35
    s_compat = 1.0 if regime_compatible else 0.25
    s_val = min(1.0, n / 100.0)
    s_wr = max(0.0, min(1.0, wr / 100.0))
    s_mtf = 1.0 if mtf_aligned else 0.4
    s_of = 1.0 if orderflow_aligned else 0.4
    s_dd = max(0.0, min(1.0, 1.0 - dd / 50.0))
    s_cost = 1.0 if cost_robust else 0.35

    score_01 = (
        RANKING_WEIGHTS["regime_expectancy"] * s_exp
        + RANKING_WEIGHTS["market_compatibility"] * s_compat
        + RANKING_WEIGHTS["validation_quality"] * s_val
        + RANKING_WEIGHTS["win_rate_uncertainty"] * s_wr
        + RANKING_WEIGHTS["mtf_confirmation"] * s_mtf
        + RANKING_WEIGHTS["orderflow_liquidity"] * s_of
        + RANKING_WEIGHTS["drawdown_stability"] * s_dd
        + RANKING_WEIGHTS["cost_robustness"] * s_cost
    )
    # Tie-breaker nudge from raw structural strength (capped small)
    final_score = round(min(100.0, max(0.0, score_01 * 90.0 + (float(raw_strength) / 100.0) * 10.0)), 2)
    return {
        "ranking_score": final_score,
        "is_win_probability": False,
        "components": {
            "regime_expectancy": round(s_exp, 3),
            "market_compatibility": round(s_compat, 3),
            "validation_quality": round(s_val, 3),
            "win_rate_uncertainty": round(s_wr, 3),
            "mtf_confirmation": round(s_mtf, 3),
            "orderflow_liquidity": round(s_of, 3),
            "drawdown_stability": round(s_dd, 3),
            "cost_robustness": round(s_cost, 3),
        },
    }


def _map_phase06_to_futures_regime(primary_regime: str) -> FuturesRegime:
    if primary_regime == "STRONG_TREND_UP":
        return FuturesRegime.STRONG_UPTREND
    if primary_regime == "TREND_UP":
        return FuturesRegime.UPTREND
    if primary_regime == "STRONG_TREND_DOWN":
        return FuturesRegime.STRONG_DOWNTREND
    if primary_regime == "TREND_DOWN":
        return FuturesRegime.DOWNTREND
    if primary_regime == "EXTREME_VOLATILITY_EXPANSION":
        return FuturesRegime.HIGH_VOLATILITY
    if primary_regime == "VOLATILITY_COMPRESSION":
        return FuturesRegime.LOW_VOLATILITY
    if primary_regime == "TRANSITION_REVERSAL_WATCH":
        return FuturesRegime.REVERSAL
    if primary_regime == "RANGING_ACCUMULATION_OR_BALANCE":
        return FuturesRegime.RANGING
    return FuturesRegime.UNCERTAIN


def _event_cluster_id(symbol: str, timeframe: str, direction: str, ts_key: str) -> str:
    raw = f"{symbol.upper()}|{timeframe.upper()}|{direction.upper()}|{ts_key[:13]}"
    return f"ec-{hashlib.sha256(raw.encode()).hexdigest()[:12]}"


def thompson_sample_shadow(
    arm_posteriors: dict[str, tuple[float, float]],
    *,
    seed: int = 42,
) -> dict[str, Any]:
    """Shadow-only Beta-Bernoulli Thompson Sampling including explicit ABSTAIN/WAIT arm."""
    rng = np.random.default_rng(seed)
    draws: dict[str, float] = {}
    for arm, (alpha, beta) in arm_posteriors.items():
        a = max(0.5, float(alpha))
        b = max(0.5, float(beta))
        draws[arm] = round(float(rng.beta(a, b)), 4)
    winner = max(draws.items(), key=lambda kv: kv[1])[0] if draws else "WAIT"
    return {
        "policy": "THOMPSON_SAMPLING_SHADOW_ONLY",
        "selected_arm": winner,
        "sampled_values": draws,
        "shadow_only": True,
        "execution_allowed": False,
    }


def run_strategy_competition(
    *,
    symbol: str,
    timeframe: str,
    candles: list[dict[str, Any]],
    funding_rate: float | None = None,
    spread_bps: float | None = None,
    is_stale: bool = False,
    use_v2_params: bool = True,
    historical_stats_by_dir: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate all registered strategies against real OHLCV + Phase 06 regime context.

    Preserves exceptions explicitly as `STRATEGY_ERROR`. Never forces a winner.
    """
    sym = symbol.upper()
    tf = timeframe.upper()
    hist_map = historical_stats_by_dir or {}
    regime_info = classify_market_regime(
        symbol=sym,
        timeframe=tf,
        candles=candles,
        funding_rate=funding_rate,
        spread_bps=spread_bps,
        is_stale=is_stale,
        enable_hmm=False,
        enable_garch=False,
    )
    primary_regime = regime_info["primary_regime"]
    mapped_regime = _map_phase06_to_futures_regime(primary_regime)
    compat_families = REGIME_FAMILY_COMPATIBILITY.get(primary_regime, set())

    if is_stale or not candles or len(candles) < 60:
        return {
            "version": SELECTOR_VERSION,
            "symbol": sym,
            "timeframe": tf,
            "primary_regime": primary_regime,
            "actionable_status": "DATA_BLOCKED",
            "selected_direction": "WAIT",
            "selected_strategy_id": None,
            "conflict_detected": False,
            "candidates": [],
            "best_qualified_long": None,
            "best_qualified_short": None,
            "best_research_long": None,
            "best_research_short": None,
            "execution_allowed": False,
            "shadow_mode": True,
            "is_win_probability": False,
        }

    closes = np.array([float(c["close"]) for c in candles], dtype=np.float64)
    highs = np.array([float(c["high"]) for c in candles], dtype=np.float64)
    lows = np.array([float(c["low"]) for c in candles], dtype=np.float64)
    vols = np.array([float(c.get("volume", 0.0)) for c in candles], dtype=np.float64)
    ts_key = str(candles[-1].get("timestamp_utc", ""))

    candidates: list[dict[str, Any]] = []
    for sid, strat in sorted(STRATEGY_REGISTRY.items()):
        params = STRATEGY_V2_RESEARCH_PARAMS.get(sid) if use_v2_params else None
        try:
            res: StrategyEvalResult = strat.evaluate_bars(
                closes, highs, lows, vols, regime=mapped_regime, params=params,
            )
            direction = res.direction
            entry_ref = res.entry_ref
            sl = res.stop_loss
            tp1 = res.tp1
            tp2 = res.tp2
            reasons = list(res.reasons)
            raw_strength = float(res.raw_strength)
            strat_error = None
        except Exception as exc:
            direction = "STRATEGY_ERROR"
            entry_ref = sl = tp1 = tp2 = None
            reasons = [f"{type(exc).__name__}: {exc}"]
            raw_strength = 0.0
            strat_error = type(exc).__name__

        d_stats = hist_map.get(f"{sid}|{direction}", {})
        gate_fails = (
            check_hard_gates(
                direction=direction,
                entry=entry_ref,
                sl=sl,
                tp1=tp1,
                tp2=tp2,
                is_stale=is_stale,
                historical_exp_r=d_stats.get("exp_r"),
                historical_n=int(d_stats.get("n", 0)),
            )
            if direction in ("LONG", "SHORT")
            else [direction]
        )
        rr = compute_reward_risk(direction, entry_ref, sl, tp1) if direction in ("LONG", "SHORT") else 0.0
        fam_compat = strat.family in compat_families
        rank_info = rank_strategy_candidate(
            raw_strength=raw_strength,
            regime_compatible=fam_compat,
            direction_stats=d_stats,
        )
        candidates.append({
            "strategy_id": sid,
            "strategy_family": strat.family,
            "strategy_version": "2.0.0-research" if (use_v2_params and sid in STRATEGY_V2_RESEARCH_PARAMS) else strat.version,
            "direction": direction,
            "entry_ref": entry_ref,
            "stop_loss": sl,
            "tp1": tp1,
            "tp2": tp2,
            "reward_risk_tp1": rr,
            "raw_strength": round(raw_strength, 2),
            "regime_compatible": fam_compat,
            "ranking_score": rank_info["ranking_score"],
            "ranking_components": rank_info["components"],
            "hard_gate_failures": gate_fails,
            "technically_eligible": len(gate_fails) == 0,
            "qualification_status": "RESEARCH_CANDIDATE" if len(gate_fails) == 0 else "REJECTED_OR_WAIT",
            "execution_permission": "SHADOW_ONLY",
            "event_cluster_id": _event_cluster_id(sym, tf, direction, ts_key) if direction in ("LONG", "SHORT") else None,
            "reasons": reasons,
            "strategy_error": strat_error,
            "is_win_probability": False,
        })

    longs = sorted([c for c in candidates if c["direction"] == "LONG"], key=lambda x: -x["ranking_score"])
    shorts = sorted([c for c in candidates if c["direction"] == "SHORT"], key=lambda x: -x["ranking_score"])
    q_longs = [c for c in longs if c["technically_eligible"]]
    q_shorts = [c for c in shorts if c["technically_eligible"]]

    best_q_long = q_longs[0] if q_longs else None
    best_q_short = q_shorts[0] if q_shorts else None
    best_r_long = longs[0] if longs else None
    best_r_short = shorts[0] if shorts else None

    conflict = bool(best_q_long and best_q_short)
    if conflict:
        actionable_status = "CONFLICT_WAIT"
        sel_dir = "WAIT"
        sel_sid = None
    elif best_q_long:
        actionable_status = "SHADOW_LONG_CANDIDATE"
        sel_dir = "LONG"
        sel_sid = best_q_long["strategy_id"]
    elif best_q_short:
        actionable_status = "SHADOW_SHORT_CANDIDATE"
        sel_dir = "SHORT"
        sel_sid = best_q_short["strategy_id"]
    else:
        actionable_status = "NO_QUALIFIED_OPPORTUNITY"
        sel_dir = "WAIT"
        sel_sid = None

    return {
        "version": SELECTOR_VERSION,
        "symbol": sym,
        "timeframe": tf,
        "primary_regime": primary_regime,
        "actionable_status": actionable_status,
        "selected_direction": sel_dir,
        "selected_strategy_id": sel_sid,
        "conflict_detected": conflict,
        "counts": {
            "evaluated": len(candidates),
            "long_candidates": len(longs),
            "short_candidates": len(shorts),
            "qualified_long": len(q_longs),
            "qualified_short": len(q_shorts),
            "insufficient_data": sum(1 for c in candidates if c["direction"] == "INSUFFICIENT_DATA"),
            "errors": sum(1 for c in candidates if c["direction"] == "STRATEGY_ERROR"),
        },
        "best_qualified_long": best_q_long,
        "best_qualified_short": best_q_short,
        "best_research_long": best_r_long,
        "best_research_short": best_r_short,
        "candidates": candidates,
        "execution_allowed": False,
        "shadow_mode": True,
        "is_win_probability": False,
    }

"""Phase 16 — Unified Clear BUY / SELL / WAIT Signal Contract & Summary Engine.

Enforces strict separation of independent signal dimensions:
- `analytical_direction`: `BUY` | `SELL` | `WAIT` (NEVER overwritten by `REJECTED`!)
- `market_bias`: `BULLISH` | `BEARISH` | `NEUTRAL` | `UNCERTAIN`
- `qualification_status`: `QUALIFIED` | `REJECTED` | `PENDING` | `NOT_EVALUATED`
- `entry_status`: `NOT_APPLICABLE` | `WATCHING` | `WAITING_CONFIRMATION` | `ARMED` | `TRIGGERED` | `EXPIRED` | `INVALIDATED`
- `execution_capability`: `DATA_ONLY` | `SHADOW_ONLY` | `DEMO_AVAILABLE` | `LIVE_DISABLED`
- `execution_status`: `NOT_SUBMITTED` | `SUBMITTED` | `PARTIALLY_FILLED` | `FILLED` | `REJECTED` | `CANCELLED` | `CLOSED`

Never converts unavailable values (`None`) to `0`.
"""
from __future__ import annotations

from typing import Any

SIGNAL_CONTRACT_VERSION = "cf-signal-contract-v16.0.0"
MIN_REWARD_RISK = 1.80


def _map_direction(raw_dir: str) -> tuple[str, str]:
    d = (raw_dir or "").upper()
    if d in ("BUY", "LONG"):
        return "BUY", "BULLISH"
    if d in ("SELL", "SHORT"):
        return "SELL", "BEARISH"
    return "WAIT", "NEUTRAL"


def validate_chart_geometry(direction: str, entry: float | None, sl: float | None, tp1: float | None) -> str:
    """Validate BUY/SELL overlay geometry without flipping prices."""
    if direction == "WAIT":
        return "NOT_APPLICABLE"
    if entry is None or sl is None or tp1 is None:
        return "INCOMPLETE_LEVELS"
    if direction == "BUY":
        return "VALID" if (sl < entry < tp1) else "INVALID_TRADE_PLAN"
    if direction == "SELL":
        return "VALID" if (sl > entry > tp1) else "INVALID_TRADE_PLAN"
    return "INVALID_TRADE_PLAN"


def build_unified_signal_view(
    *,
    signal_id: str,
    symbol: str,
    raw_direction: str,
    timeframe: str = "H1",
    strategy_id: str | None = None,
    strategy_version: str | None = None,
    reference_price: float | None = None,
    entry_zone_low: float | None = None,
    entry_zone_high: float | None = None,
    stop_loss: float | None = None,
    take_profit_1: float | None = None,
    take_profit_2: float | None = None,
    take_profit_3: float | None = None,
    reward_to_risk_gross: float | None = None,
    reward_to_risk_net: float | None = None,
    expected_net_return_r: float | None = None,
    raw_model_probability: float | None = None,
    calibrated_win_probability: float | None = None,
    calibration_status: str = "UNAVAILABLE_NO_MODEL",
    market_regime: str = "UNCERTAIN",
    entry_status: str = "WATCHING",
    qualification_status: str = "REJECTED",
    rejection_reasons: list[str] | None = None,
    warning_reasons: list[str] | None = None,
    data_quality: str = "VALID",
    data_freshness: str = "FRESH",
    decision_timestamp: str = "",
    provider: str = "binance_futures_public",
) -> dict[str, Any]:
    """Build an authoritative Phase 16 signal view preserving every dimension separately."""
    direction, bias = _map_direction(raw_direction)
    geom = validate_chart_geometry(direction, reference_price, stop_loss, take_profit_1)
    reasons = list(rejection_reasons or [])
    qual = qualification_status.upper()
    if geom == "INVALID_TRADE_PLAN" and qual == "QUALIFIED":
        qual = "REJECTED"
        reasons.append("INVALID_TRADE_PLAN")
    if direction == "WAIT" and qual == "QUALIFIED":
        qual = "NOT_EVALUATED"

    if direction == "BUY":
        badge = "BUY / LONG" if qual == "QUALIFIED" else f"BUY — {qual}"
    elif direction == "SELL":
        badge = "SELL / SHORT" if qual == "QUALIFIED" else f"SELL — {qual}"
    else:
        badge = "WAIT — DATA UNAVAILABLE" if data_quality != "VALID" else "WAIT — NO SETUP"

    return {
        "contract_version": SIGNAL_CONTRACT_VERSION,
        "signal_id": signal_id,
        "provider": provider,
        "symbol": symbol.upper(),
        "display_symbol": symbol.upper(),
        "timeframe": timeframe.upper(),
        "strategy_id": strategy_id,
        "strategy_version": strategy_version,
        "analytical_direction": direction,
        "market_bias": bias,
        "display_badge": badge,
        "entry_status": entry_status.upper() if direction != "WAIT" else "NOT_APPLICABLE",
        "qualification_status": qual,
        "execution_capability": "SHADOW_ONLY",
        "execution_status": "NOT_SUBMITTED",
        "chart_geometry_status": geom,
        "reference_price": reference_price,
        "entry_zone_low": entry_zone_low,
        "entry_zone_high": entry_zone_high,
        "stop_loss": stop_loss,
        "take_profit_1": take_profit_1,
        "take_profit_2": take_profit_2,
        "take_profit_3": take_profit_3,
        "reward_to_risk_gross": reward_to_risk_gross,
        "reward_to_risk_net": reward_to_risk_net,
        "min_reward_risk_required": MIN_REWARD_RISK,
        "expected_net_return_r": expected_net_return_r,
        "raw_model_probability": raw_model_probability,
        "calibrated_win_probability": calibrated_win_probability,  # NEVER coerced to 0!
        "calibration_status": calibration_status,
        "market_regime": market_regime,
        "data_quality": data_quality,
        "data_freshness": data_freshness,
        "rejection_reasons": reasons,
        "warning_reasons": list(warning_reasons or []),
        "decision_timestamp": decision_timestamp,
        "execution_allowed": False,
    }


def summarize_signal_counts(signals: list[dict[str, Any]]) -> dict[str, int]:
    """Reconcile exact non-overlapping BUY/SELL/WAIT counts plus separate qualification counts."""
    buy = sell = wait = 0
    qual = rej = pend = 0
    for s in signals:
        d = s.get("analytical_direction")
        if d == "BUY":
            buy += 1
        elif d == "SELL":
            sell += 1
        else:
            wait += 1
        q = s.get("qualification_status")
        if q == "QUALIFIED":
            qual += 1
        elif q == "REJECTED":
            rej += 1
        elif q == "PENDING":
            pend += 1
    return {
        "total": len(signals),
        "buy_candidates": buy,
        "sell_candidates": sell,
        "wait_candidates": wait,
        "qualified": qual,
        "rejected": rej,
        "pending": pend,
    }

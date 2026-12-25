"""Phase 01 — Canonical Instrument Identity, Per-Component Freshness, Data Quality Score & Unified Snapshot Contract.

Key guarantees:
- Prevents cross-provider symbol contamination (provider + venue + market_type + native_symbol).
- Never labels stale data as LIVE.
- Uses data-type and timeframe-aware freshness SLAs (never a 5s tick SLA on D1 candles or funding).
- Data-quality score is strictly a data-integrity metric, NEVER a predicted win probability.
- Preserves analytical_direction separately from qualification_status and execution_allowed.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

# Explicit timeframe- and data-type-aware freshness SLAs (seconds)
FRESHNESS_SLA_SEC: dict[str, float] = {
    "tick": 30.0,
    "orderbook": 15.0,
    "trade_stream": 30.0,
    "funding": 28_800.0,      # 8 hours (Binance Futures funding interval)
    "open_interest": 3_600.0, # 1 hour
    "liquidation": 3_600.0,   # 1 hour
    "metadata": 86_400.0,     # 24 hours
    "candle_M1": 120.0,
    "candle_M5": 600.0,
    "candle_M15": 1_800.0,
    "candle_M30": 3_600.0,
    "candle_H1": 7_200.0,
    "candle_H4": 28_800.0,
    "candle_D1": 172_800.0,
    "analysis": 21_600.0,     # 6 hours Stage B SLA
}

# Transparent documented weights summing to 100.0
DQ_WEIGHTS: dict[str, float] = {
    "price_freshness": 20.0,
    "candle_completeness": 20.0,
    "timestamp_consistency": 10.0,
    "orderbook_integrity": 10.0,
    "spread_quality": 10.0,
    "liquidity_availability": 10.0,
    "derivatives_availability": 10.0,
    "metadata_validity": 5.0,
    "analysis_freshness": 5.0,
}


def canonical_instrument_id(
    provider: str,
    venue: str,
    market_type: str,
    native_symbol: str,
) -> str:
    """Build an unambiguous cross-provider instrument identity supporting Unicode symbols."""
    p = (provider or "unknown").strip().lower()
    v = (venue or "unknown").strip().upper()
    m = (market_type or "unknown").strip().upper()
    s = (native_symbol or "unknown").strip()
    return f"{p}::{v}::{m}::{s}"


def classify_component_freshness(
    age_seconds: float | None,
    *,
    data_type: str,
    timeframe: str | None = None,
    transport: str = "WS_LIVE",
    market_closed: bool = False,
) -> str:
    """Classify a single data component without ever relabeling stale data as LIVE."""
    if market_closed:
        return "MARKET_CLOSED"
    if age_seconds is None or age_seconds < 0:
        return "DATA_UNAVAILABLE"
    key = f"candle_{timeframe.upper()}" if (data_type == "candle" and timeframe) else data_type
    sla = FRESHNESS_SLA_SEC.get(key, FRESHNESS_SLA_SEC.get(data_type, 300.0))
    if age_seconds > sla:
        return "STALE"
    return "REST_FALLBACK" if transport.upper() == "REST_FALLBACK" else "LIVE"


def assess_instrument_data_quality(
    *,
    symbol: str,
    provider: str = "binance_futures_public",
    price_age_sec: float | None = None,
    transport: str = "WS_LIVE",
    candle_count: int = 0,
    min_candles_required: int = 60,
    candle_age_sec: float | None = None,
    timeframe: str = "M15",
    timestamps_monotonic: bool = True,
    orderbook_valid: bool = False,
    orderbook_crossed: bool = False,
    spread_bps: float | None = None,
    quote_volume_24h_usd: float | None = None,
    has_funding: bool = False,
    has_open_interest: bool = False,
    metadata_valid: bool = False,
    analysis_age_sec: float | None = None,
    market_closed: bool = False,
) -> dict[str, Any]:
    """Transparent per-component data-quality assessment. NEVER a win probability."""
    components: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    critical: list[str] = []

    p_state = classify_component_freshness(price_age_sec, data_type="tick", transport=transport, market_closed=market_closed)
    components["price_freshness"] = {"status": p_state, "age_sec": price_age_sec, "sla_sec": FRESHNESS_SLA_SEC["tick"], "weight": DQ_WEIGHTS["price_freshness"]}
    if p_state in ("STALE", "DATA_UNAVAILABLE"):
        critical.append(f"price_{p_state.lower()}")

    c_state = classify_component_freshness(candle_age_sec, data_type="candle", timeframe=timeframe, transport=transport, market_closed=market_closed)
    c_ok = candle_count >= min_candles_required and c_state in ("LIVE", "REST_FALLBACK")
    if candle_count < min_candles_required:
        c_state = "PARTIAL_DATA" if candle_count > 0 else "DATA_UNAVAILABLE"
        missing.append(f"candles({candle_count}/{min_candles_required})")
    components["candle_completeness"] = {"status": c_state, "count": candle_count, "required": min_candles_required, "weight": DQ_WEIGHTS["candle_completeness"]}
    if not c_ok and not market_closed:
        critical.append(f"candles_{c_state.lower()}")

    ts_state = "LIVE" if timestamps_monotonic else "DATA_UNAVAILABLE"
    components["timestamp_consistency"] = {"status": ts_state, "monotonic": timestamps_monotonic, "weight": DQ_WEIGHTS["timestamp_consistency"]}
    if not timestamps_monotonic:
        critical.append("non_monotonic_timestamps")

    ob_state = "DATA_UNAVAILABLE" if (not orderbook_valid or orderbook_crossed) else ("REST_FALLBACK" if transport.upper() == "REST_FALLBACK" else "LIVE")
    components["orderbook_integrity"] = {"status": ob_state, "crossed": orderbook_crossed, "weight": DQ_WEIGHTS["orderbook_integrity"]}
    if orderbook_crossed:
        critical.append("crossed_orderbook")
    elif not orderbook_valid:
        missing.append("orderbook")

    sp_ok = spread_bps is not None and 0.0 <= spread_bps <= 25.0
    components["spread_quality"] = {"status": "LIVE" if sp_ok else ("PARTIAL_DATA" if spread_bps is not None else "DATA_UNAVAILABLE"), "spread_bps": spread_bps, "weight": DQ_WEIGHTS["spread_quality"]}

    liq_ok = quote_volume_24h_usd is not None and quote_volume_24h_usd >= 1_000_000.0
    components["liquidity_availability"] = {"status": "LIVE" if liq_ok else ("PARTIAL_DATA" if quote_volume_24h_usd is not None else "DATA_UNAVAILABLE"), "quote_volume_24h_usd": quote_volume_24h_usd, "weight": DQ_WEIGHTS["liquidity_availability"]}

    d_score = (0.5 if has_funding else 0.0) + (0.5 if has_open_interest else 0.0)
    d_state = "LIVE" if d_score == 1.0 else ("PARTIAL_DATA" if d_score > 0 else "DATA_UNAVAILABLE")
    components["derivatives_availability"] = {"status": d_state, "has_funding": has_funding, "has_open_interest": has_open_interest, "weight": DQ_WEIGHTS["derivatives_availability"]}
    if d_score < 1.0:
        missing.append("derivatives")

    components["metadata_validity"] = {"status": "LIVE" if metadata_valid else "DATA_UNAVAILABLE", "weight": DQ_WEIGHTS["metadata_validity"]}
    a_state = classify_component_freshness(analysis_age_sec, data_type="analysis", transport=transport, market_closed=market_closed)
    components["analysis_freshness"] = {"status": a_state, "age_sec": analysis_age_sec, "sla_sec": FRESHNESS_SLA_SEC["analysis"], "weight": DQ_WEIGHTS["analysis_freshness"]}

    earned = 0.0
    for name, info in components.items():
        st = info["status"]
        w = float(info["weight"])
        if st in ("LIVE", "REST_FALLBACK"):
            earned += w
        elif st == "PARTIAL_DATA":
            earned += w * 0.5

    overall = "MARKET_CLOSED" if market_closed else ("CRITICAL_FAILURE" if critical else ("HIGH_QUALITY" if earned >= 85.0 else "DEGRADED"))
    return {
        "symbol": symbol,
        "provider": provider,
        "overall_status": overall,
        "quality_score": round(earned, 2),
        "is_win_probability": False,
        "components": components,
        "missing_data": missing,
        "critical_failures": critical,
    }


def preserve_analytical_direction(
    direction: str,
    qualification_status: str,
    rejection_reason: str | None = None,
) -> dict[str, Any]:
    """Preserve analytical direction (LONG/SHORT/NEUTRAL/UNKNOWN) separately from qualification."""
    d = (direction or "UNKNOWN").upper()
    if d not in ("LONG", "SHORT", "NEUTRAL", "WAIT"):
        d = "UNKNOWN"
    q = (qualification_status or "UNAVAILABLE").upper()
    return {
        "analytical_direction": "NEUTRAL" if d == "WAIT" else d,
        "qualification_status": q,
        "rejection_reason": rejection_reason,
        "execution_allowed": False,  # Phase 01 safety lock: SHADOW / DATA_ONLY
    }


def build_unified_market_snapshot(
    *,
    scan_cycle_id: str,
    provider: str,
    market_type: str,
    eligible_count: int,
    screened_count: int,
    detailed_analyzed_count: int,
    fresh_count: int,
    stale_count: int,
    pending_count: int,
    failed_count: int,
    raw_directional_opinions: int,
    unique_directional_opportunities: int,
    wait_count: int,
    rejected_count: int,
    qualified_count: int,
    market_data_timestamp_utc: str | None = None,
) -> dict[str, Any]:
    """Unified snapshot contract with explicit scope labels for every counter."""
    now_iso = datetime.now(UTC).isoformat()
    sid = f"snap-{hashlib.sha256(f'{scan_cycle_id}|{provider}|{now_iso}'.encode()).hexdigest()[:12]}"
    return {
        "snapshot_id": sid,
        "scan_cycle_id": scan_cycle_id,
        "provider": provider,
        "market_type": market_type,
        "snapshot_created_utc": now_iso,
        "market_data_timestamp_utc": market_data_timestamp_utc,
        "instrument_scope": {
            "eligible": int(eligible_count),
            "screened_stage_a": int(screened_count),
            "detailed_analyzed_historical": int(detailed_analyzed_count),
            "fresh_within_sla": int(fresh_count),
            "stale_beyond_sla": int(stale_count),
            "pending": int(pending_count),
            "failed": int(failed_count),
        },
        "signal_scope": {
            "raw_directional_opinions": int(raw_directional_opinions),
            "unique_directional_opportunities": int(unique_directional_opportunities),
            "wait_count": int(wait_count),
            "rejected_count": int(rejected_count),
            "qualified_count": int(qualified_count),
        },
        "dimensions_note": "instrument_scope counters are per-instrument; signal_scope separates opinions from unique opportunities.",
    }

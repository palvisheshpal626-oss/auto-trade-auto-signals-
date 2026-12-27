"""HighProbabilityOpportunityHunter — Honest Tiered Discovery Inside Universal Architecture.

Probability Tiers (strictly based on VALIDATED calibrated probabilities ONLY):
- TIER_80_PLUS: 80.0% – 100.0% (validated BSS > 0, n >= 100, positive EV, net R:R >= 1.80)
- TIER_70_79:   70.0% – 79.99% (validated)
- TIER_60_69:   60.0% – 69.99% (validated)
- TIER_BELOW_60: < 60.0% (validated)
- UNAVAILABLE:  no validated calibrated probability (experimental estimates tracked separately!)

Never converts ranking scores, technical indicator counts, or historical strategy win rates
into individual trade win probabilities. Never fabricates an 80%+ signal (`execution_allowed=False`).
"""
from __future__ import annotations

from datetime import UTC, datetime
import time
from typing import Any

from app.core.universal_intelligence_engine import (
    SAFETY_LOCK,
    discover_eligible_universe,
)
from app.crypto_futures.full_universe_batch_scanner import classify_instrument_category, filter_universe_by_category
from app.crypto_futures.trade_win_probability_service import evaluate_trade_win_probability

HUNTER_VERSION = "high-prob-hunter-v1.0.0"

TIER_80 = "80%+"
TIER_70 = "70-79.99%"
TIER_60 = "60-69.99%"
TIER_LT60 = "BELOW_60%"
TIER_UNAVAIL = "UNAVAILABLE"


def classify_probability_tier(prob_contract: dict[str, Any]) -> str:
    """Assign tier STRICTLY from validated trade_win_prob_pct (NEVER experimental or ranking score)."""
    if not prob_contract.get("is_validated"):
        return TIER_UNAVAIL
    pw = prob_contract.get("trade_win_prob_pct")
    if pw is None:
        return TIER_UNAVAIL
    val = float(pw)
    if val >= 80.0:
        return TIER_80
    if val >= 70.0:
        return TIER_70
    if val >= 60.0:
        return TIER_60
    return TIER_LT60


def hunt_high_probability_opportunities(
    *,
    category: str = "ALL MARKETS",
    candidates: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Scan the complete eligible universe (zero cap) and classify honestly into probability tiers."""
    t0 = time.perf_counter()
    if candidates is None:
        full_u = discover_eligible_universe()
        eligible = filter_universe_by_category(full_u, category)
        items: list[dict[str, Any]] = []
        for sym in eligible:
            # Evaluate BOTH LONG and SHORT independently where models exist
            for d in ("LONG", "SHORT"):
                p = evaluate_trade_win_probability(
                    symbol=sym,
                    direction=d,
                    is_fresh=True,
                    strategy_validated=False,
                    breakeven_required_prob_pct=34.60,
                )
                if p.get("experimental_win_prob_pct") is not None or d == "LONG":
                    items.append({
                        "symbol": sym,
                        "category": classify_instrument_category(sym),
                        "direction": d,
                        "trade_probability": p,
                    })
        total_scanned = len(eligible)
    else:
        items = list(candidates)
        total_scanned = len(items)

    tiers: dict[str, list[dict[str, Any]]] = {
        TIER_80: [],
        TIER_70: [],
        TIER_60: [],
        TIER_LT60: [],
        TIER_UNAVAIL: [],
    }
    experimental_watchlist: list[dict[str, Any]] = []

    for it in items:
        tp = it.get("trade_probability") or {}
        tier = classify_probability_tier(tp)
        row = {
            "symbol": it.get("symbol"),
            "category": it.get("category") or classify_instrument_category(str(it.get("symbol") or "")),
            "direction": it.get("direction"),
            "tier": tier,
            "is_validated": bool(tp.get("is_validated")),
            "validated_win_prob_pct": tp.get("trade_win_prob_pct"),
            "validated_loss_prob_pct": tp.get("trade_loss_prob_pct"),
            "experimental_win_prob_pct": tp.get("experimental_win_prob_pct"),
            "historical_strategy_win_rate_pct": tp.get("historical_strategy_win_rate_pct"),
            "effective_sample_size": tp.get("effective_sample_size"),
            "unavailable_reason": tp.get("unavailable_reason"),
            "validation_progress": tp.get("validation_progress"),
        }
        tiers[tier].append(row)
        if tier == TIER_UNAVAIL and tp.get("experimental_win_prob_pct") is not None:
            experimental_watchlist.append(row)

    experimental_watchlist.sort(key=lambda r: float(r.get("experimental_win_prob_pct") or 0.0), reverse=True)
    for k in (TIER_80, TIER_70, TIER_60, TIER_LT60):
        tiers[k].sort(key=lambda r: float(r.get("validated_win_prob_pct") or 0.0), reverse=True)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    n80 = len(tiers[TIER_80])
    if n80 > 0:
        top = tiers[TIER_80][0]
        moti_msg = (
            f"Hi Vishesh! Found {n80} certified 80%+ opportunity(ies). Top: {top['symbol']} {top['direction']} "
            f"at {top['validated_win_prob_pct']:.2f}% validated win probability."
        )
    else:
        moti_msg = (
            f"Hi Vishesh! Scanned {total_scanned} eligible markets in {category}. "
            f"Zero certified 80%+ opportunities exist right now ({len(experimental_watchlist)} unvalidated experimental estimates tracked separately)."
        )

    return {
        "hunter_version": HUNTER_VERSION,
        "category": category.upper(),
        "markets_scanned": total_scanned,
        "tier_counts": {k: len(v) for k, v in tiers.items()},
        "tier_80_plus": tiers[TIER_80],
        "tier_70_79": tiers[TIER_70],
        "tier_60_69": tiers[TIER_60],
        "tier_below_60": tiers[TIER_LT60],
        "experimental_watchlist_not_validated": experimental_watchlist[:25],
        "moti_summary": moti_msg,
        "elapsed_ms": elapsed_ms,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "safety_lock": dict(SAFETY_LOCK),
    }

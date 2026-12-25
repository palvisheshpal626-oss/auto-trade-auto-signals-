"""Persistent Economic Event Clustering & Conflict Resolution Aggregator.

Preserves EVERY raw strategy opinion unchanged while:
1. Assigning deterministic `event_cluster_id = sha256(symbol|direction|hour)[:12]`.
2. Separating duplicate strategy opinions from distinct economic opportunities.
3. Detecting same-symbol `LONG` vs `SHORT` conflicts and retaining `WAIT` when
   directional disagreement cannot be resolved reliably.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from typing import Any


def compute_event_cluster_id(symbol: str, direction: str, timestamp_utc: str) -> str:
    """Deterministic 1-hour bucket economic event cluster ID."""
    hour_bucket = (timestamp_utc or "")[:13]
    key = f"{symbol.upper()}|{direction.upper()}|{hour_bucket}"
    return f"evc-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]}"


def aggregate_active_signals(signals: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate raw active directional signals into clusters and conflict-safe decisions."""
    by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    clusters: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for s in signals:
        d = str(s.get("direction") or "").upper()
        st = str(s.get("lifecycle_state") or "").upper()
        if d not in ("LONG", "SHORT") or st not in ("ACTIVE", "VALIDATED", "TP1_HIT"):
            continue
        sym = str(s.get("instrument") or "").upper()
        ts = str(s.get("candle_timestamp_utc") or s.get("generation_timestamp_utc") or "")
        cid = compute_event_cluster_id(sym, d, ts)
        enriched = {**s, "event_cluster_id": cid}
        by_symbol[sym].append(enriched)
        clusters[cid].append(enriched)

    resolved_opportunities: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []

    for sym, items in sorted(by_symbol.items()):
        longs = [x for x in items if str(x.get("direction")).upper() == "LONG"]
        shorts = [x for x in items if str(x.get("direction")).upper() == "SHORT"]
        if longs and shorts:
            # Conservative conflict rule: retain WAIT unless one side has unanimous regime support
            reg = str(items[0].get("market_regime") or "").upper()
            resolved_dir = "WAIT"
            reason = "UNRESOLVED_LONG_SHORT_CONFLICT"
            if "UPTREND" in reg and len(longs) >= len(shorts):
                resolved_dir = "WAIT"  # Stay conservative: flag for human/SHADOW review
                reason = f"CONFLICT_IN_{reg}_RETAINED_WAIT"
            elif "DOWNTREND" in reg and len(shorts) >= len(longs):
                resolved_dir = "WAIT"
                reason = f"CONFLICT_IN_{reg}_RETAINED_WAIT"
            conflicts.append({
                "symbol": sym,
                "long_opinions": len(longs),
                "short_opinions": len(shorts),
                "market_regime": reg,
                "resolved_direction": resolved_dir,
                "reason": reason,
            })
            resolved_opportunities.append({
                "symbol": sym,
                "resolved_direction": resolved_dir,
                "raw_opinions": len(items),
                "cluster_ids": sorted({x["event_cluster_id"] for x in items}),
                "conflict": True,
                "reason": reason,
            })
        else:
            side = "LONG" if longs else "SHORT"
            best = max(items, key=lambda x: float(x.get("rank_score") or 0.0))
            resolved_opportunities.append({
                "symbol": sym,
                "resolved_direction": side,
                "raw_opinions": len(items),
                "unique_strategies": sorted({str(x.get("strategy_id")) for x in items}),
                "cluster_ids": sorted({x["event_cluster_id"] for x in items}),
                "best_signal_id": best.get("signal_id"),
                "best_rank_score": best.get("rank_score"),
                "conflict": False,
                "reason": "CONSENSUS_SINGLE_DIRECTION",
            })

    return {
        "raw_active_directional": sum(len(v) for v in by_symbol.values()),
        "unique_symbols": len(by_symbol),
        "unique_event_clusters": len(clusters),
        "duplicate_opinions_collapsed": sum(len(v) for v in by_symbol.values()) - len(by_symbol),
        "conflict_count": len(conflicts),
        "conflicts": conflicts,
        "resolved_opportunities": resolved_opportunities,
    }

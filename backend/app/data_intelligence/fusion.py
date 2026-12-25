"""Data Fusion Engine & Safe Provider Fallback Engine (Phase 4 & Phase 6)."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from app.data_intelligence.models import (
    DataClassification,
    DataSourceRecord,
    FallbackEvent,
    NormalizedMarketRecord,
    SourceStatus,
)


def normalize_symbol(raw_symbol: str) -> str:
    s = raw_symbol.strip().upper().replace("/", "").replace("-", "")
    if s in ("XXBTZUSD", "XBTUSD", "BTCUSDT", "BTCUSD"):
        return "BTCUSD"
    if s in ("XETHZUSD", "ETHUSDT", "ETHUSD"):
        return "ETHUSD"
    return s


class DataFusionEngine:
    """Validates, normalizes, and compares multi-source records without silent averaging."""

    def __init__(self, max_stale_sec: float = 120.0, max_divergence_pct: float = 1.5) -> None:
        self.max_stale_sec = max_stale_sec
        self.max_divergence_pct = max_divergence_pct

    def validate_record(self, rec: NormalizedMarketRecord) -> NormalizedMarketRecord:
        now = datetime.now(UTC)
        age_sec = max(0.0, (now - rec.event_timestamp_utc).total_seconds())
        if rec.data_type == "QUOTE":
            bid = rec.payload.get("bid")
            ask = rec.payload.get("ask")
            if (
                bid is None
                or ask is None
                or not math.isfinite(float(bid))
                or not math.isfinite(float(ask))
                or float(bid) <= 0
                or float(ask) < float(bid)
            ):
                rec.quality_score = 0.0
                rec.quality_status = "INVALID"
                return rec

        if rec.realtime_status == "REALTIME" and age_sec > self.max_stale_sec:
            rec.quality_score = 0.4
            rec.quality_status = "STALE"
            return rec

        rec.quality_score = 1.0 if rec.realtime_status == "REALTIME" else 0.85
        rec.quality_status = "VALID"
        return rec

    def compare_quotes(self, symbol: str, records: list[NormalizedMarketRecord]) -> dict[str, Any]:
        """Compare overlapping quotes across providers without silently averaging."""
        validated = [self.validate_record(r) for r in records]
        valid_mids: list[tuple[str, float, DataClassification]] = []
        for r in validated:
            if r.quality_status == "VALID" and r.data_type == "QUOTE":
                mid = (float(r.payload["bid"]) + float(r.payload["ask"])) / 2.0
                valid_mids.append((r.provider_id, mid, r.classification))

        divergence_pct = 0.0
        divergent = False
        if len(valid_mids) >= 2:
            mids = [m[1] for m in valid_mids]
            min_m, max_m = min(mids), max(mids)
            if min_m > 0:
                divergence_pct = ((max_m - min_m) / min_m) * 100.0
                divergent = divergence_pct > self.max_divergence_pct

        # Authoritative policy: BROKER_MT5 for MT5 Forex; ACTUAL_EXCHANGE primary for Crypto
        selected: NormalizedMarketRecord | None = None
        for cls in (
            DataClassification.BROKER_MT5,
            DataClassification.ACTUAL_EXCHANGE,
            DataClassification.MACRO_OFFICIAL,
            DataClassification.AGGREGATED_DELAYED,
        ):
            matches = [
                r for r in validated if r.classification == cls and r.quality_status == "VALID"
            ]
            if matches:
                selected = matches[0]
                break

        return {
            "normalized_symbol": normalize_symbol(symbol),
            "selected_provider": selected.provider_id if selected else None,
            "selected_classification": selected.classification.value if selected else None,
            "selected_record": selected.model_dump(mode="json") if selected else None,
            "divergence_pct": round(divergence_pct, 4),
            "divergent": divergent,
            "all_sources": [r.model_dump(mode="json") for r in validated],
        }


class FallbackEngine:
    """Safe provider fallback respecting market, data type, and realtime constraints."""

    def __init__(self) -> None:
        self.events: list[FallbackEvent] = []

    def classify_failure(self, status: SourceStatus) -> str:
        if status == SourceStatus.RATE_LIMITED:
            return "RATE_LIMIT"
        if status == SourceStatus.AUTH_REQUIRED:
            return "AUTH"
        if status in (SourceStatus.UNSUPPORTED, SourceStatus.DISABLED):
            return "PERMANENT"
        return "TEMPORARY"

    def select_fallback(
        self,
        failed_source: DataSourceRecord,
        candidates: list[DataSourceRecord],
        symbol: str,
        data_type: str,
    ) -> FallbackEvent:
        failure_type = self.classify_failure(failed_source.status)
        compatible = [
            c
            for c in candidates
            if c.id != failed_source.id
            and c.category == failed_source.category
            and c.status in (SourceStatus.HEALTHY, SourceStatus.CONNECTED)
            and c.is_realtime == failed_source.is_realtime
            and any(dt in c.data_types for dt in failed_source.data_types)
        ]
        compatible.sort(key=lambda c: (c.priority, -c.reliability_score))

        if compatible:
            chosen = compatible[0]
            evt = FallbackEvent(
                id=f"fb-{uuid.uuid4().hex[:8]}",
                market=failed_source.category,
                symbol=symbol,
                data_type=data_type,
                failed_provider_id=failed_source.id,
                failure_type=failure_type,
                fallback_provider_id=chosen.id,
                status="SWITCHED",
                reason=(
                    f"{failed_source.id} ({failed_source.status.value}) -> "
                    f"switched to {chosen.id} (same category & realtime class)."
                ),
            )
        else:
            evt = FallbackEvent(
                id=f"fb-{uuid.uuid4().hex[:8]}",
                market=failed_source.category,
                symbol=symbol,
                data_type=data_type,
                failed_provider_id=failed_source.id,
                failure_type=failure_type,
                fallback_provider_id=None,
                status="NO_COMPATIBLE_FALLBACK",
                reason=(
                    f"No healthy {failed_source.category} provider with matching "
                    f"realtime={failed_source.is_realtime}; refusing invalid substitution."
                ),
            )
        self.events.insert(0, evt)
        self.events = self.events[:100]
        return evt

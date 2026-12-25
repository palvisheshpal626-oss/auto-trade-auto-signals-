"""Displacement, Order Blocks, Mitigation Tracker, Breaker/Mitigation & FVG/IFVG (M05 + M06)."""

from app.intelligence.chart_ta.indicators import IndicatorEngine
from app.intelligence.chart_ta.models import TrendDirection
from app.intelligence.smc_pa.models import (
    DisplacementEvent,
    MitigationState,
    SMCZone,
    SMCZoneType,
    StructureEvent,
    StructureTier,
)
from app.market_data.models import NormalizedCandle


class DisplacementDetector:
    """Detects ATR-relative directional price displacement using M03 ATR."""

    def __init__(self, indicator_engine: IndicatorEngine) -> None:
        self.indicators = indicator_engine

    def detect(
        self,
        candles: list[NormalizedCandle],
        atr_multiplier: float = 1.5,
    ) -> list[DisplacementEvent]:
        if len(candles) < 16:
            return []
        atr_res = self.indicators.calculate(candles, "ATR", {"period": 14})
        atr_series = atr_res.series.get("value", [])
        events: list[DisplacementEvent] = []
        sym = candles[0].broker_symbol
        tf = candles[0].timeframe

        for i, c in enumerate(candles):
            atr_val = atr_series[i] if i < len(atr_series) else None
            if atr_val is None or atr_val <= 0:
                continue
            body = abs(c.close - c.open)
            ratio = body / atr_val
            if ratio >= atr_multiplier:
                direction = TrendDirection.BULLISH if c.close > c.open else TrendDirection.BEARISH
                strength = "STRONG" if ratio >= atr_multiplier * 1.5 else "MODERATE"
                events.append(
                    DisplacementEvent(
                        symbol=sym,
                        timeframe=tf,
                        candle_index=i,
                        timestamp_utc=c.timestamp_utc,
                        direction=direction,
                        body_to_atr_ratio=round(ratio, 3),
                        strength=strength,
                        evidence=f"Body {body:.5f} = {ratio:.2f}x ATR({atr_val:.5f})",
                    )
                )
        return events


def track_zone_lifecycle(
    zone: SMCZone,
    candles: list[NormalizedCandle],
    start_idx: int,
) -> SMCZone:
    """Update zone mitigation state chronologically from start_idx + 1 onward."""
    state = zone.mitigation_state
    retests = zone.retest_count
    fill_pct = zone.fill_percentage
    updated_at = zone.updated_at_utc
    span = max(zone.upper_price - zone.lower_price, 1e-12)

    for c in candles[start_idx + 1 :]:
        if state == MitigationState.INVALIDATED:
            break

        if zone.direction == TrendDirection.BULLISH:
            if c.close < zone.lower_price:
                state = MitigationState.INVALIDATED
                fill_pct = 100.0
                updated_at = c.timestamp_utc
                break
            if c.low <= zone.upper_price:
                retests += 1
                updated_at = c.timestamp_utc
                penetration = (zone.upper_price - max(c.low, zone.lower_price)) / span * 100.0
                fill_pct = max(fill_pct, min(100.0, round(penetration, 2)))
                if c.low <= zone.lower_price:
                    state = MitigationState.FULLY_MITIGATED
                elif fill_pct >= 50.0:
                    state = MitigationState.PARTIALLY_MITIGATED
                elif state == MitigationState.FRESH:
                    state = MitigationState.TOUCHED
        else:
            if c.close > zone.upper_price:
                state = MitigationState.INVALIDATED
                fill_pct = 100.0
                updated_at = c.timestamp_utc
                break
            if c.high >= zone.lower_price:
                retests += 1
                updated_at = c.timestamp_utc
                penetration = (min(c.high, zone.upper_price) - zone.lower_price) / span * 100.0
                fill_pct = max(fill_pct, min(100.0, round(penetration, 2)))
                if c.high >= zone.upper_price:
                    state = MitigationState.FULLY_MITIGATED
                elif fill_pct >= 50.0:
                    state = MitigationState.PARTIALLY_MITIGATED
                elif state == MitigationState.FRESH:
                    state = MitigationState.TOUCHED

    return zone.model_copy(
        update={
            "mitigation_state": state,
            "retest_count": retests,
            "fill_percentage": fill_pct,
            "updated_at_utc": updated_at,
        }
    )


class OrderBlockEngine:
    """Detects Order Blocks linked to BOS/CHoCH/MSS and converts violated OBs."""

    def detect_order_blocks(
        self,
        candles: list[NormalizedCandle],
        structure_events: list[StructureEvent],
        tier: StructureTier = StructureTier.EXTERNAL,
    ) -> tuple[list[SMCZone], list[SMCZone], list[SMCZone]]:
        """Return (order_blocks, breaker_blocks, mitigation_blocks)."""
        obs: list[SMCZone] = []
        breakers: list[SMCZone] = []
        mitigation_blocks: list[SMCZone] = []
        if not candles or not structure_events:
            return obs, breakers, mitigation_blocks

        sym = candles[0].broker_symbol
        tf = candles[0].timeframe

        for ev in structure_events:
            idx = ev.source_candle_index
            if idx <= 1:
                continue
            # Look back up to 10 bars for the last opposing candle prior to the structural impulse
            origin_idx: int | None = None
            for j in range(idx - 1, max(-1, idx - 11), -1):
                c = candles[j]
                if ev.direction == TrendDirection.BULLISH and c.close < c.open:
                    origin_idx = j
                    break
                if ev.direction == TrendDirection.BEARISH and c.close > c.open:
                    origin_idx = j
                    break
            if origin_idx is None:
                continue

            oc = candles[origin_idx]
            upper = (
                max(oc.open, oc.high)
                if ev.direction == TrendDirection.BEARISH
                else max(oc.open, oc.close)
            )
            lower = (
                min(oc.open, oc.low)
                if ev.direction == TrendDirection.BULLISH
                else min(oc.open, oc.close)
            )
            if upper <= lower:
                upper, lower = oc.high, oc.low

            ob = SMCZone(
                zone_id=f"OB-{tier.value}-{origin_idx}-{ev.event_id}",
                symbol=sym,
                timeframe=tf,
                zone_type=SMCZoneType.ORDER_BLOCK,
                direction=ev.direction,
                tier=tier,
                upper_price=round(upper, 6),
                lower_price=round(lower, 6),
                midpoint=round((upper + lower) / 2.0, 6),
                created_at_utc=candles[idx].timestamp_utc,
                updated_at_utc=candles[idx].timestamp_utc,
                source_candle_indices=[origin_idx, idx],
                source_event_id=ev.event_id,
                invalidation_level=round(
                    lower if ev.direction == TrendDirection.BULLISH else upper, 6
                ),
                metadata={
                    "displacement_confirmed": ev.displacement_confirmed,
                    "origin_event": ev.event_type,
                },
            )
            tracked = track_zone_lifecycle(ob, candles, idx)
            obs.append(tracked)

            # Violated OB -> Breaker Block (if displacement confirmed) or Mitigation Block
            if tracked.mitigation_state == MitigationState.INVALIDATED:
                opp_dir = (
                    TrendDirection.BEARISH
                    if tracked.direction == TrendDirection.BULLISH
                    else TrendDirection.BULLISH
                )
                if ev.displacement_confirmed:
                    breakers.append(
                        tracked.model_copy(
                            update={
                                "zone_id": f"BRK-{tracked.zone_id}",
                                "zone_type": SMCZoneType.BREAKER_BLOCK,
                                "direction": opp_dir,
                                "mitigation_state": MitigationState.FRESH,
                                "metadata": {
                                    "converted_from": tracked.zone_id,
                                    "evidence": "Violated OB with displacement",
                                },
                            }
                        )
                    )
                else:
                    mitigation_blocks.append(
                        tracked.model_copy(
                            update={
                                "zone_id": f"MIT-{tracked.zone_id}",
                                "zone_type": SMCZoneType.MITIGATION_BLOCK,
                                "direction": opp_dir,
                                "mitigation_state": MitigationState.FRESH,
                                "metadata": {
                                    "converted_from": tracked.zone_id,
                                    "evidence": "Violated OB without full displacement",
                                },
                            }
                        )
                    )

        return obs, breakers, mitigation_blocks


class FVGEngine:
    """Detects 3-candle Fair Value Gaps (FVG) and Inverse FVGs (IFVG)."""

    def detect(
        self,
        candles: list[NormalizedCandle],
        min_gap_pct: float = 0.0001,
    ) -> tuple[list[SMCZone], list[SMCZone]]:
        """Return (fvgs, ifvgs) with closed-bar confirmation and lifecycle tracking."""
        fvgs: list[SMCZone] = []
        ifvgs: list[SMCZone] = []
        if len(candles) < 3:
            return fvgs, ifvgs

        sym = candles[0].broker_symbol
        tf = candles[0].timeframe

        for i in range(2, len(candles)):
            c1, c2, c3 = candles[i - 2], candles[i - 1], candles[i]
            # Bullish FVG: c1.high < c3.low
            if c1.high < c3.low:
                gap = c3.low - c1.high
                if gap / max(c2.close, 1e-12) >= min_gap_pct:
                    zone = SMCZone(
                        zone_id=f"FVG-BULL-{i}",
                        symbol=sym,
                        timeframe=tf,
                        zone_type=SMCZoneType.FVG,
                        direction=TrendDirection.BULLISH,
                        upper_price=round(c3.low, 6),
                        lower_price=round(c1.high, 6),
                        midpoint=round((c3.low + c1.high) / 2.0, 6),
                        created_at_utc=c3.timestamp_utc,
                        updated_at_utc=c3.timestamp_utc,
                        source_candle_indices=[i - 2, i - 1, i],
                        invalidation_level=round(c1.high, 6),
                        metadata={"gap_size": round(gap, 6)},
                    )
                    tracked = track_zone_lifecycle(zone, candles, i)
                    fvgs.append(tracked)
                    if tracked.mitigation_state == MitigationState.INVALIDATED:
                        ifvg = self._check_ifvg(tracked, candles, i)
                        if ifvg is not None:
                            ifvgs.append(ifvg)

            # Bearish FVG: c1.low > c3.high
            elif c1.low > c3.high:
                gap = c1.low - c3.high
                if gap / max(c2.close, 1e-12) >= min_gap_pct:
                    zone = SMCZone(
                        zone_id=f"FVG-BEAR-{i}",
                        symbol=sym,
                        timeframe=tf,
                        zone_type=SMCZoneType.FVG,
                        direction=TrendDirection.BEARISH,
                        upper_price=round(c1.low, 6),
                        lower_price=round(c3.high, 6),
                        midpoint=round((c1.low + c3.high) / 2.0, 6),
                        created_at_utc=c3.timestamp_utc,
                        updated_at_utc=c3.timestamp_utc,
                        source_candle_indices=[i - 2, i - 1, i],
                        invalidation_level=round(c1.low, 6),
                        metadata={"gap_size": round(gap, 6)},
                    )
                    tracked = track_zone_lifecycle(zone, candles, i)
                    fvgs.append(tracked)
                    if tracked.mitigation_state == MitigationState.INVALIDATED:
                        ifvg = self._check_ifvg(tracked, candles, i)
                        if ifvg is not None:
                            ifvgs.append(ifvg)

        return fvgs, ifvgs

    @staticmethod
    def _check_ifvg(
        fvg: SMCZone, candles: list[NormalizedCandle], created_idx: int
    ) -> SMCZone | None:
        """Convert a violated FVG to an IFVG only after a retest in the opposing direction."""
        opp_dir = (
            TrendDirection.BEARISH
            if fvg.direction == TrendDirection.BULLISH
            else TrendDirection.BULLISH
        )
        violated_idx: int | None = None
        for idx in range(created_idx + 1, len(candles)):
            c = candles[idx]
            if fvg.direction == TrendDirection.BULLISH and c.close < fvg.lower_price:
                violated_idx = idx
                break
            if fvg.direction == TrendDirection.BEARISH and c.close > fvg.upper_price:
                violated_idx = idx
                break
        if violated_idx is None:
            return None

        # Require a retest candle after violation to confirm IFVG behavior
        retested = False
        for c in candles[violated_idx + 1 :]:
            if fvg.lower_price <= c.high and c.low <= fvg.upper_price:
                retested = True
                break
        if not retested:
            return None

        return fvg.model_copy(
            update={
                "zone_id": f"IFVG-{fvg.zone_id}",
                "zone_type": SMCZoneType.IFVG,
                "direction": opp_dir,
                "mitigation_state": MitigationState.TOUCHED,
                "metadata": {
                    "original_fvg": fvg.zone_id,
                    "original_direction": fvg.direction.value,
                    "violation_candle_idx": violated_idx,
                },
            }
        )

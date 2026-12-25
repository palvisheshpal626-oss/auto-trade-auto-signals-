"""Fractal Swing Point Detector & Market Structure State Machine (M05 + M06).

Strictly enforces closed-bar right-side confirmation (confirmation_index = index + right)
so zero future-candle information leaks into historical or live outputs.
"""

import numpy as np

from app.intelligence.chart_ta.models import TrendDirection
from app.intelligence.smc_pa.models import (
    ConfirmationState,
    StructureEvent,
    StructureLabel,
    StructureTier,
    SwingPoint,
    SwingType,
)
from app.market_data.models import NormalizedCandle


class FractalSwingDetector:
    """Configurable fractal swing high/low detector for Internal & External tiers."""

    def detect(
        self,
        candles: list[NormalizedCandle],
        tier: StructureTier = StructureTier.EXTERNAL,
        left: int = 5,
        right: int = 5,
        min_distance_pct: float = 0.0,
    ) -> list[SwingPoint]:
        """Detect confirmed (and latest developing) fractal swing points."""
        n = len(candles)
        if n < left + 2:
            return []

        h = np.array([c.high for c in candles], dtype=np.float64)
        l = np.array([c.low for c in candles], dtype=np.float64)  # noqa: E741
        sym = candles[0].broker_symbol
        tf = candles[0].timeframe

        swings: list[SwingPoint] = []
        last_high_price: float | None = None
        last_low_price: float | None = None

        for i in range(left, n):
            is_confirmed = (i + right) < n
            r_end = min(n, i + right + 1)
            conf_idx = i + right if is_confirmed else n - 1
            conf_state = (
                ConfirmationState.CONFIRMED if is_confirmed else ConfirmationState.DEVELOPING
            )

            win_h = h[i - left : r_end]
            win_l = l[i - left : r_end]

            # Swing High
            if len(win_h) > 0 and h[i] == np.max(win_h) and np.sum(win_h == h[i]) == 1:
                if (
                    min_distance_pct <= 0
                    or last_high_price is None
                    or abs(h[i] - last_high_price) / max(last_high_price, 1e-12) >= min_distance_pct
                ):
                    label: StructureLabel | None = None
                    if last_high_price is not None:
                        label = StructureLabel.HH if h[i] > last_high_price else StructureLabel.LH
                    last_high_price = float(h[i])
                    swings.append(
                        SwingPoint(
                            swing_id=f"SW-{tier.value}-H-{i}",
                            symbol=sym,
                            timeframe=tf,
                            tier=tier,
                            swing_type=SwingType.HIGH,
                            structure_label=label,
                            price=float(h[i]),
                            candle_timestamp_utc=candles[i].timestamp_utc,
                            confirmation_timestamp_utc=candles[conf_idx].timestamp_utc,
                            candle_index=i,
                            confirmation_index=conf_idx,
                            strength=left + right,
                            confirmation_state=conf_state,
                        )
                    )

            # Swing Low
            if len(win_l) > 0 and l[i] == np.min(win_l) and np.sum(win_l == l[i]) == 1:
                if (
                    min_distance_pct <= 0
                    or last_low_price is None
                    or abs(l[i] - last_low_price) / max(last_low_price, 1e-12) >= min_distance_pct
                ):
                    label_l: StructureLabel | None = None
                    if last_low_price is not None:
                        label_l = StructureLabel.HL if l[i] > last_low_price else StructureLabel.LL
                    last_low_price = float(l[i])
                    swings.append(
                        SwingPoint(
                            swing_id=f"SW-{tier.value}-L-{i}",
                            symbol=sym,
                            timeframe=tf,
                            tier=tier,
                            swing_type=SwingType.LOW,
                            structure_label=label_l,
                            price=float(l[i]),
                            candle_timestamp_utc=candles[i].timestamp_utc,
                            confirmation_timestamp_utc=candles[conf_idx].timestamp_utc,
                            candle_index=i,
                            confirmation_index=conf_idx,
                            strength=left + right,
                            confirmation_state=conf_state,
                        )
                    )

        swings.sort(key=lambda s: s.candle_index)
        return swings


class StructureStateMachine:
    """Deterministic BOS, CHoCH, and MSS state machine."""

    def analyze(
        self,
        candles: list[NormalizedCandle],
        swings: list[SwingPoint],
        tier: StructureTier = StructureTier.EXTERNAL,
        confirmation_method: str = "CLOSE",
        displacement_indices: set[int] | None = None,
    ) -> dict[str, object]:
        """Walk candles chronologically and emit confirmed BOS, CHoCH, and MSS events."""
        confirmed_swings = [
            s for s in swings if s.confirmation_state == ConfirmationState.CONFIRMED
        ]
        if not candles or len(confirmed_swings) < 2:
            return {
                "trend": TrendDirection.NEUTRAL,
                "events": [],
                "bos": [],
                "choch": [],
                "mss": [],
                "protected_high": None,
                "protected_low": None,
            }

        sym = candles[0].broker_symbol
        tf = candles[0].timeframe
        disp_set = displacement_indices or set()

        trend = TrendDirection.NEUTRAL
        active_high: SwingPoint | None = None
        active_low: SwingPoint | None = None
        broken_highs: set[str] = set()
        broken_lows: set[str] = set()
        events: list[StructureEvent] = []

        # Index swings by confirmation_index so they only become visible AFTER confirmation
        swings_by_conf: dict[int, list[SwingPoint]] = {}
        for s in confirmed_swings:
            swings_by_conf.setdefault(s.confirmation_index, []).append(s)

        for idx, c in enumerate(candles):
            for s in swings_by_conf.get(idx, []):
                if s.swing_type == SwingType.HIGH:
                    active_high = s
                else:
                    active_low = s

            price_up = c.close if confirmation_method == "CLOSE" else c.high
            price_dn = c.close if confirmation_method == "CLOSE" else c.low
            has_disp = idx in disp_set

            # Bullish break above active confirmed swing high
            if (
                active_high is not None
                and active_high.swing_id not in broken_highs
                and price_up > active_high.price
            ):
                broken_highs.add(active_high.swing_id)
                prev_t = trend
                if prev_t == TrendDirection.BEARISH:
                    ev_type = "MSS" if has_disp else "CHOCH"
                else:
                    ev_type = "BOS"
                trend = TrendDirection.BULLISH
                events.append(
                    StructureEvent(
                        event_id=f"{ev_type}-{tier.value}-{idx}",
                        event_type=ev_type,
                        symbol=sym,
                        timeframe=tf,
                        tier=tier,
                        direction=TrendDirection.BULLISH,
                        previous_trend=prev_t,
                        broken_level=active_high.price,
                        breakout_price=price_up,
                        event_timestamp_utc=c.timestamp_utc,
                        confirmation_timestamp_utc=c.timestamp_utc,
                        confirmation_method=confirmation_method,
                        displacement_confirmed=has_disp,
                        evidence=(
                            f"Broke {active_high.swing_id} ({active_high.price:.5f}) "
                            f"via {confirmation_method}"
                        ),
                        source_candle_index=idx,
                    )
                )

            # Bearish break below active confirmed swing low
            if (
                active_low is not None
                and active_low.swing_id not in broken_lows
                and price_dn < active_low.price
            ):
                broken_lows.add(active_low.swing_id)
                prev_t = trend
                if prev_t == TrendDirection.BULLISH:
                    ev_type = "MSS" if has_disp else "CHOCH"
                else:
                    ev_type = "BOS"
                trend = TrendDirection.BEARISH
                events.append(
                    StructureEvent(
                        event_id=f"{ev_type}-{tier.value}-{idx}",
                        event_type=ev_type,
                        symbol=sym,
                        timeframe=tf,
                        tier=tier,
                        direction=TrendDirection.BEARISH,
                        previous_trend=prev_t,
                        broken_level=active_low.price,
                        breakout_price=price_dn,
                        event_timestamp_utc=c.timestamp_utc,
                        confirmation_timestamp_utc=c.timestamp_utc,
                        confirmation_method=confirmation_method,
                        displacement_confirmed=has_disp,
                        evidence=(
                            f"Broke {active_low.swing_id} ({active_low.price:.5f}) "
                            f"via {confirmation_method}"
                        ),
                        source_candle_index=idx,
                    )
                )

        return {
            "trend": trend,
            "events": events,
            "bos": [e for e in events if e.event_type == "BOS"],
            "choch": [e for e in events if e.event_type == "CHOCH"],
            "mss": [e for e in events if e.event_type == "MSS"],
            "protected_high": active_high,
            "protected_low": active_low,
        }

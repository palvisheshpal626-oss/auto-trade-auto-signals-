"""Support & Resistance Zone Engine and Fibonacci Analysis Engine (M03 / M04)."""

from app.intelligence.chart_ta.chart_formations import find_confirmed_swings
from app.intelligence.chart_ta.models import (
    FibonacciAnalysisResult,
    SupportResistanceZone,
    TrendDirection,
)
from app.market_data.models import NormalizedCandle

DEFAULT_RETRACEMENT_RATIOS = [0.236, 0.382, 0.5, 0.618, 0.786]
DEFAULT_EXTENSION_RATIOS = [1.272, 1.618, 2.618]


class SupportResistanceEngine:
    """Detects clustered horizontal S/R zones from confirmed swing highs/lows."""

    def detect_zones(
        self,
        candles: list[NormalizedCandle],
        swing_window: int = 3,
        tolerance_pct: float = 0.0025,
        min_touches: int = 2,
    ) -> tuple[list[SupportResistanceZone], list[SupportResistanceZone]]:
        """Return (support_zones, resistance_zones) sorted by strength descending."""
        if len(candles) < 2 * swing_window + 1:
            return [], []

        highs, lows = find_confirmed_swings(candles, window=swing_window)
        last_close = candles[-1].close

        def cluster(points: list[dict[str, object]], zone_type: str) -> list[SupportResistanceZone]:
            if not points:
                return []
            prices = sorted(float(p["price"]) for p in points)  # type: ignore[arg-type]
            clusters: list[list[float]] = []
            for pr in prices:
                if (
                    not clusters
                    or abs(pr - clusters[-1][0]) / max(clusters[-1][0], 1e-12) > tolerance_pct
                ):
                    clusters.append([pr])
                else:
                    clusters[-1].append(pr)

            zones: list[SupportResistanceZone] = []
            for grp in clusters:
                if len(grp) < min_touches:
                    continue
                lvl = round(sum(grp) / len(grp), 6)
                z_low = round(min(grp), 6)
                z_high = round(max(grp), 6)
                touches = len(grp)
                strength = round(min(100.0, touches * 25.0), 2)

                if zone_type == "SUPPORT":
                    status = (
                        "BROKEN"
                        if last_close < z_low
                        else (
                            "RETESTED"
                            if z_low <= last_close <= z_high * (1 + tolerance_pct)
                            else "ACTIVE"
                        )
                    )
                else:
                    status = (
                        "BROKEN"
                        if last_close > z_high
                        else (
                            "RETESTED"
                            if z_low * (1 - tolerance_pct) <= last_close <= z_high
                            else "ACTIVE"
                        )
                    )

                zones.append(
                    SupportResistanceZone(
                        zone_type=zone_type,
                        price_level=lvl,
                        zone_low=z_low,
                        zone_high=z_high,
                        touch_count=touches,
                        strength_score=strength,
                        status=status,
                        explanation=(
                            f"{touches} confirmed swing touches within "
                            f"{tolerance_pct * 100:.2f}% tolerance"
                        ),
                    )
                )
            zones.sort(key=lambda z: (-z.strength_score, -z.touch_count))
            return zones

        return cluster(lows, "SUPPORT"), cluster(highs, "RESISTANCE")


class FibonacciEngine:
    """Automatic swing-based and manual-anchor Fibonacci Retracement & Extension."""

    def calculate(
        self,
        candles: list[NormalizedCandle],
        swing_window: int = 3,
        anchor_high: float | None = None,
        anchor_low: float | None = None,
        direction: TrendDirection | None = None,
        retracement_ratios: list[float] | None = None,
        extension_ratios: list[float] | None = None,
    ) -> FibonacciAnalysisResult | None:
        if not candles:
            return None

        ret_ratios = retracement_ratios or DEFAULT_RETRACEMENT_RATIOS
        ext_ratios = extension_ratios or DEFAULT_EXTENSION_RATIOS
        last_close = candles[-1].close

        if anchor_high is not None and anchor_low is not None:
            hi = anchor_high
            lo = anchor_low
            dir_final = direction or TrendDirection.BULLISH
            method = "MANUAL_ANCHOR"
        else:
            highs, lows = find_confirmed_swings(candles, window=swing_window)
            if not highs or not lows:
                hi = max(c.high for c in candles)
                lo = min(c.low for c in candles)
                dir_final = (
                    TrendDirection.BULLISH
                    if candles[-1].close >= candles[0].open
                    else TrendDirection.BEARISH
                )
                method = "RANGE_EXTREMA_FALLBACK"
            else:
                last_h = highs[-1]
                last_l = lows[-1]
                hi = float(last_h["price"])
                lo = float(last_l["price"])
                dir_final = (
                    TrendDirection.BULLISH
                    if last_h["index"] > last_l["index"]
                    else TrendDirection.BEARISH
                )
                method = f"CONFIRMED_SWING_W{swing_window}"

        span = max(hi - lo, 1e-12)
        retracements: dict[str, float] = {}
        extensions: dict[str, float] = {}

        if dir_final == TrendDirection.BULLISH:
            for r in ret_ratios:
                retracements[f"{r * 100:.1f}%"] = round(hi - span * r, 6)
            for e in ext_ratios:
                extensions[f"{e * 100:.1f}%"] = round(lo + span * e, 6)
            invalidated = last_close < lo
        else:
            for r in ret_ratios:
                retracements[f"{r * 100:.1f}%"] = round(lo + span * r, 6)
            for e in ext_ratios:
                extensions[f"{e * 100:.1f}%"] = round(hi - span * e, 6)
            invalidated = last_close > hi

        return FibonacciAnalysisResult(
            direction=dir_final,
            anchor_high=round(hi, 6),
            anchor_low=round(lo, 6),
            anchor_method=method,
            retracement_levels=retracements,
            extension_levels=extensions,
            invalidated=invalidated,
            explanation=f"{dir_final.value} Fibonacci from {lo:.5f} to {hi:.5f} ({method})",
        )

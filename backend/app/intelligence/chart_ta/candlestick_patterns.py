"""21 Candlestick Pattern Recognition Engine (M03 / M04).

Strictly evaluates closed candles with zero lookahead and zero duplicate records.
"""

from app.intelligence.chart_ta.models import CandlestickPatternDetection, TrendDirection
from app.market_data.models import NormalizedCandle

CANDLESTICK_PATTERN_NAMES: list[str] = [
    "DOJI",
    "DRAGONFLY_DOJI",
    "GRAVESTONE_DOJI",
    "HAMMER",
    "INVERTED_HAMMER",
    "HANGING_MAN",
    "SHOOTING_STAR",
    "BULLISH_MARUBOZU",
    "BEARISH_MARUBOZU",
    "BULLISH_ENGULFING",
    "BEARISH_ENGULFING",
    "BULLISH_HARAMI",
    "BEARISH_HARAMI",
    "PIERCING_LINE",
    "DARK_CLOUD_COVER",
    "MORNING_STAR",
    "EVENING_STAR",
    "THREE_WHITE_SOLDIERS",
    "THREE_BLACK_CROWS",
    "THREE_INSIDE_UP",
    "THREE_INSIDE_DOWN",
]


def _body(c: NormalizedCandle) -> float:
    return abs(c.close - c.open)


def _range(c: NormalizedCandle) -> float:
    return max(c.high - c.low, 1e-12)


def _upper_wick(c: NormalizedCandle) -> float:
    return c.high - max(c.open, c.close)


def _lower_wick(c: NormalizedCandle) -> float:
    return min(c.open, c.close) - c.low


def _is_bull(c: NormalizedCandle) -> bool:
    return c.close > c.open


def _is_bear(c: NormalizedCandle) -> bool:
    return c.close < c.open


class CandlestickPatternEngine:
    """Detects all 21 candlestick patterns deterministically on closed bars."""

    def list_patterns(self) -> list[str]:
        return list(CANDLESTICK_PATTERN_NAMES)

    def detect_all(
        self,
        candles: list[NormalizedCandle],
        sensitivity: float = 0.1,
    ) -> list[CandlestickPatternDetection]:
        """Scan chronological closed candles and return non-duplicate detections."""
        if not candles:
            return []

        detections: list[CandlestickPatternDetection] = []
        seen: set[tuple[str, int]] = set()

        def add(
            name: str,
            cat: str,
            idx: int,
            direction: TrendDirection,
            strength: float,
            involved: list[NormalizedCandle],
            conditions: str,
        ) -> None:
            key = (name, idx)
            if key in seen:
                return
            seen.add(key)
            ref = involved[-1]
            detections.append(
                CandlestickPatternDetection(
                    pattern_name=name,
                    category=cat,
                    symbol=ref.broker_symbol,
                    timeframe=ref.timeframe,
                    timestamp_utc=ref.timestamp_utc,
                    candle_index=idx,
                    direction=direction,
                    strength=round(min(max(strength, 0.0), 1.0), 3),
                    ohlc_involved=[
                        {"open": x.open, "high": x.high, "low": x.low, "close": x.close}
                        for x in involved
                    ],
                    conditions=conditions,
                    confirmed=True,
                )
            )

        for i, c in enumerate(candles):
            rng = _range(c)
            body = _body(c)
            uw = _upper_wick(c)
            lw = _lower_wick(c)
            body_ratio = body / rng

            # Prior micro-trend context (uses only past bars <= i-1, zero lookahead)
            prior_down = i >= 2 and candles[i - 1].close < candles[i - 2].close
            prior_up = i >= 2 and candles[i - 1].close > candles[i - 2].close

            # --- Single-Candle Patterns (9) ---
            if body_ratio <= sensitivity:
                if lw >= 0.6 * rng and uw <= 0.15 * rng:
                    add(
                        "DRAGONFLY_DOJI",
                        "SINGLE",
                        i,
                        TrendDirection.BULLISH,
                        0.75,
                        [c],
                        "Small body near high with long lower wick",
                    )
                elif uw >= 0.6 * rng and lw <= 0.15 * rng:
                    add(
                        "GRAVESTONE_DOJI",
                        "SINGLE",
                        i,
                        TrendDirection.BEARISH,
                        0.75,
                        [c],
                        "Small body near low with long upper wick",
                    )
                else:
                    add(
                        "DOJI",
                        "SINGLE",
                        i,
                        TrendDirection.NEUTRAL,
                        0.6,
                        [c],
                        "Open and close nearly equal",
                    )

            if 0.05 < body_ratio <= 0.35:
                if lw >= 2.0 * body and uw <= 0.3 * body:
                    if prior_up:
                        add(
                            "HANGING_MAN",
                            "SINGLE",
                            i,
                            TrendDirection.BEARISH,
                            0.7,
                            [c],
                            "Small upper body + long lower wick after upswing",
                        )
                    else:
                        add(
                            "HAMMER",
                            "SINGLE",
                            i,
                            TrendDirection.BULLISH,
                            0.75,
                            [c],
                            "Small upper body + long lower wick",
                        )
                if uw >= 2.0 * body and lw <= 0.3 * body:
                    if prior_down:
                        add(
                            "INVERTED_HAMMER",
                            "SINGLE",
                            i,
                            TrendDirection.BULLISH,
                            0.7,
                            [c],
                            "Small lower body + long upper wick after downswing",
                        )
                    else:
                        add(
                            "SHOOTING_STAR",
                            "SINGLE",
                            i,
                            TrendDirection.BEARISH,
                            0.75,
                            [c],
                            "Small lower body + long upper wick",
                        )

            if body_ratio >= 0.85:
                if _is_bull(c):
                    add(
                        "BULLISH_MARUBOZU",
                        "SINGLE",
                        i,
                        TrendDirection.BULLISH,
                        0.85,
                        [c],
                        "Full bullish body with minimal wicks",
                    )
                elif _is_bear(c):
                    add(
                        "BEARISH_MARUBOZU",
                        "SINGLE",
                        i,
                        TrendDirection.BEARISH,
                        0.85,
                        [c],
                        "Full bearish body with minimal wicks",
                    )

            # --- Two-Candle Patterns (6) ---
            if i >= 1:
                p = candles[i - 1]
                p_body = _body(p)
                if (
                    _is_bear(p)
                    and _is_bull(c)
                    and c.open <= p.close
                    and c.close >= p.open
                    and body > p_body
                ):
                    add(
                        "BULLISH_ENGULFING",
                        "TWO_CANDLE",
                        i,
                        TrendDirection.BULLISH,
                        0.85,
                        [p, c],
                        "Bullish body engulfs prior bearish body",
                    )
                if (
                    _is_bull(p)
                    and _is_bear(c)
                    and c.open >= p.close
                    and c.close <= p.open
                    and body > p_body
                ):
                    add(
                        "BEARISH_ENGULFING",
                        "TWO_CANDLE",
                        i,
                        TrendDirection.BEARISH,
                        0.85,
                        [p, c],
                        "Bearish body engulfs prior bullish body",
                    )
                if (
                    _is_bear(p)
                    and _is_bull(c)
                    and c.open >= p.close
                    and c.close <= p.open
                    and body < p_body
                ):
                    add(
                        "BULLISH_HARAMI",
                        "TWO_CANDLE",
                        i,
                        TrendDirection.BULLISH,
                        0.7,
                        [p, c],
                        "Small bullish candle inside prior bearish body",
                    )
                if (
                    _is_bull(p)
                    and _is_bear(c)
                    and c.open <= p.close
                    and c.close >= p.open
                    and body < p_body
                ):
                    add(
                        "BEARISH_HARAMI",
                        "TWO_CANDLE",
                        i,
                        TrendDirection.BEARISH,
                        0.7,
                        [p, c],
                        "Small bearish candle inside prior bullish body",
                    )
                mid_p = (p.open + p.close) / 2.0
                if (
                    _is_bear(p)
                    and _is_bull(c)
                    and c.open < p.low
                    and c.close > mid_p
                    and c.close < p.open
                ):
                    add(
                        "PIERCING_LINE",
                        "TWO_CANDLE",
                        i,
                        TrendDirection.BULLISH,
                        0.75,
                        [p, c],
                        "Gapped below low and closed above prior midpoint",
                    )
                if (
                    _is_bull(p)
                    and _is_bear(c)
                    and c.open > p.high
                    and c.close < mid_p
                    and c.close > p.open
                ):
                    add(
                        "DARK_CLOUD_COVER",
                        "TWO_CANDLE",
                        i,
                        TrendDirection.BEARISH,
                        0.75,
                        [p, c],
                        "Gapped above high and closed below prior midpoint",
                    )

            # --- Three-Candle Patterns (6) ---
            if i >= 2:
                c1, c2, c3 = candles[i - 2], candles[i - 1], c
                b1, b2 = _body(c1), _body(c2)
                if (
                    _is_bear(c1)
                    and b2 < 0.4 * max(b1, 1e-12)
                    and _is_bull(c3)
                    and c3.close > (c1.open + c1.close) / 2.0
                ):
                    add(
                        "MORNING_STAR",
                        "THREE_CANDLE",
                        i,
                        TrendDirection.BULLISH,
                        0.9,
                        [c1, c2, c3],
                        "Bearish candle, small star, strong bullish close",
                    )
                if (
                    _is_bull(c1)
                    and b2 < 0.4 * max(b1, 1e-12)
                    and _is_bear(c3)
                    and c3.close < (c1.open + c1.close) / 2.0
                ):
                    add(
                        "EVENING_STAR",
                        "THREE_CANDLE",
                        i,
                        TrendDirection.BEARISH,
                        0.9,
                        [c1, c2, c3],
                        "Bullish candle, small star, strong bearish close",
                    )
                if (
                    _is_bull(c1)
                    and _is_bull(c2)
                    and _is_bull(c3)
                    and c2.close > c1.close
                    and c3.close > c2.close
                ):
                    add(
                        "THREE_WHITE_SOLDIERS",
                        "THREE_CANDLE",
                        i,
                        TrendDirection.BULLISH,
                        0.85,
                        [c1, c2, c3],
                        "Three consecutive higher bullish closes",
                    )
                if (
                    _is_bear(c1)
                    and _is_bear(c2)
                    and _is_bear(c3)
                    and c2.close < c1.close
                    and c3.close < c2.close
                ):
                    add(
                        "THREE_BLACK_CROWS",
                        "THREE_CANDLE",
                        i,
                        TrendDirection.BEARISH,
                        0.85,
                        [c1, c2, c3],
                        "Three consecutive lower bearish closes",
                    )
                if (
                    _is_bear(c1)
                    and _is_bull(c2)
                    and c2.open >= c1.close
                    and c2.close <= c1.open
                    and _is_bull(c3)
                    and c3.close > c1.open
                ):
                    add(
                        "THREE_INSIDE_UP",
                        "THREE_CANDLE",
                        i,
                        TrendDirection.BULLISH,
                        0.8,
                        [c1, c2, c3],
                        "Bullish Harami confirmed by higher 3rd close",
                    )
                if (
                    _is_bull(c1)
                    and _is_bear(c2)
                    and c2.open <= c1.close
                    and c2.close >= c1.open
                    and _is_bear(c3)
                    and c3.close < c1.open
                ):
                    add(
                        "THREE_INSIDE_DOWN",
                        "THREE_CANDLE",
                        i,
                        TrendDirection.BEARISH,
                        0.8,
                        [c1, c2, c3],
                        "Bearish Harami confirmed by lower 3rd close",
                    )

        return detections

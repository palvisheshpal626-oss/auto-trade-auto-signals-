"""14 Chart Formation Recognition Engine (M03 / M04).

Uses strictly confirmed closed-bar swing points (left/right window k) so no
formation is detected earlier than it could have been confirmed in real time.
"""

from typing import Any

import numpy as np

from app.intelligence.chart_ta.models import ChartFormationDetection
from app.market_data.models import NormalizedCandle

CHART_FORMATION_NAMES: list[str] = [
    "DOUBLE_TOP",
    "DOUBLE_BOTTOM",
    "HEAD_AND_SHOULDERS",
    "INVERSE_HEAD_AND_SHOULDERS",
    "TRIPLE_TOP",
    "TRIPLE_BOTTOM",
    "ASCENDING_TRIANGLE",
    "DESCENDING_TRIANGLE",
    "SYMMETRICAL_TRIANGLE",
    "RISING_WEDGE",
    "FALLING_WEDGE",
    "BULLISH_FLAG",
    "BEARISH_FLAG",
    "RECTANGLE_CONSOLIDATION",
]


def find_confirmed_swings(
    candles: list[NormalizedCandle], window: int = 3
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Identify swing highs and swing lows confirmed at index i + window (no lookahead)."""
    n = len(candles)
    highs: list[dict[str, Any]] = []
    lows: list[dict[str, Any]] = []
    if n < 2 * window + 1:
        return highs, lows

    h_arr = np.array([c.high for c in candles], dtype=np.float64)
    l_arr = np.array([c.low for c in candles], dtype=np.float64)

    for i in range(window, n - window):
        win_h = h_arr[i - window : i + window + 1]
        win_l = l_arr[i - window : i + window + 1]
        if h_arr[i] == np.max(win_h) and np.sum(win_h == h_arr[i]) == 1:
            highs.append(
                {
                    "type": "HIGH",
                    "index": i,
                    "confirmed_at_index": i + window,
                    "price": float(h_arr[i]),
                    "timestamp_utc": candles[i].timestamp_utc.isoformat(),
                }
            )
        if l_arr[i] == np.min(win_l) and np.sum(win_l == l_arr[i]) == 1:
            lows.append(
                {
                    "type": "LOW",
                    "index": i,
                    "confirmed_at_index": i + window,
                    "price": float(l_arr[i]),
                    "timestamp_utc": candles[i].timestamp_utc.isoformat(),
                }
            )
    return highs, lows


class ChartFormationEngine:
    """Deterministic recognition for all 14 chart formations."""

    def list_formations(self) -> list[str]:
        return list(CHART_FORMATION_NAMES)

    def detect_all(
        self,
        candles: list[NormalizedCandle],
        swing_window: int = 3,
        tolerance_pct: float = 0.004,
    ) -> list[ChartFormationDetection]:
        """Detect chart formations from confirmed swings."""
        n = len(candles)
        if n < max(15, 2 * swing_window + 5):
            return []

        highs, lows = find_confirmed_swings(candles, window=swing_window)
        last_close = candles[-1].close
        sym = candles[-1].broker_symbol
        tf = candles[-1].timeframe
        end_ts = candles[-1].timestamp_utc
        formations: list[ChartFormationDetection] = []

        def near(a: float, b: float) -> bool:
            return abs(a - b) / max(abs(b), 1e-12) <= tolerance_pct

        # 1. Double Top
        if len(highs) >= 2 and len(lows) >= 1:
            h1, h2 = highs[-2], highs[-1]
            if near(h1["price"], h2["price"]):
                mids = [x for x in lows if h1["index"] < x["index"] < h2["index"]]
                if mids:
                    neck = min(x["price"] for x in mids)
                    upper = max(h1["price"], h2["price"])
                    status = (
                        "BREAKDOWN_DOWN"
                        if last_close < neck
                        else ("INVALIDATED" if last_close > upper else "FORMING")
                    )
                    formations.append(
                        ChartFormationDetection(
                            formation_name="DOUBLE_TOP",
                            symbol=sym,
                            timeframe=tf,
                            start_timestamp_utc=candles[h1["index"]].timestamp_utc,
                            end_timestamp_utc=end_ts,
                            swing_points=[h1, mids[0], h2],
                            upper_boundary=upper,
                            lower_boundary=neck,
                            breakout_status=status,
                            confirmed=(status == "BREAKDOWN_DOWN"),
                            invalidation_level=upper,
                            explanation=(
                                f"Two swing highs near {upper:.5f} with neckline at {neck:.5f}"
                            ),
                        )
                    )

        # 2. Double Bottom
        if len(lows) >= 2 and len(highs) >= 1:
            l1, l2 = lows[-2], lows[-1]
            if near(l1["price"], l2["price"]):
                mids = [x for x in highs if l1["index"] < x["index"] < l2["index"]]
                if mids:
                    neck = max(x["price"] for x in mids)
                    lower = min(l1["price"], l2["price"])
                    status = (
                        "BREAKOUT_UP"
                        if last_close > neck
                        else ("INVALIDATED" if last_close < lower else "FORMING")
                    )
                    formations.append(
                        ChartFormationDetection(
                            formation_name="DOUBLE_BOTTOM",
                            symbol=sym,
                            timeframe=tf,
                            start_timestamp_utc=candles[l1["index"]].timestamp_utc,
                            end_timestamp_utc=end_ts,
                            swing_points=[l1, mids[0], l2],
                            upper_boundary=neck,
                            lower_boundary=lower,
                            breakout_status=status,
                            confirmed=(status == "BREAKOUT_UP"),
                            invalidation_level=lower,
                            explanation=(
                                f"Two swing lows near {lower:.5f} with neckline at {neck:.5f}"
                            ),
                        )
                    )

        # 3 & 4. Head & Shoulders / Inverse H&S
        if len(highs) >= 3 and len(lows) >= 2:
            ls, hd, rs = highs[-3], highs[-2], highs[-1]
            if (
                hd["price"] > ls["price"]
                and hd["price"] > rs["price"]
                and near(ls["price"], rs["price"])
            ):
                neck = min(lows[-1]["price"], lows[-2]["price"])
                status = "BREAKDOWN_DOWN" if last_close < neck else "FORMING"
                formations.append(
                    ChartFormationDetection(
                        formation_name="HEAD_AND_SHOULDERS",
                        symbol=sym,
                        timeframe=tf,
                        start_timestamp_utc=candles[ls["index"]].timestamp_utc,
                        end_timestamp_utc=end_ts,
                        swing_points=[ls, hd, rs],
                        upper_boundary=hd["price"],
                        lower_boundary=neck,
                        breakout_status=status,
                        confirmed=(status == "BREAKDOWN_DOWN"),
                        invalidation_level=hd["price"],
                        explanation="Left/right shoulders symmetric below head",
                    )
                )

        if len(lows) >= 3 and len(highs) >= 2:
            ls, hd, rs = lows[-3], lows[-2], lows[-1]
            if (
                hd["price"] < ls["price"]
                and hd["price"] < rs["price"]
                and near(ls["price"], rs["price"])
            ):
                neck = max(highs[-1]["price"], highs[-2]["price"])
                status = "BREAKOUT_UP" if last_close > neck else "FORMING"
                formations.append(
                    ChartFormationDetection(
                        formation_name="INVERSE_HEAD_AND_SHOULDERS",
                        symbol=sym,
                        timeframe=tf,
                        start_timestamp_utc=candles[ls["index"]].timestamp_utc,
                        end_timestamp_utc=end_ts,
                        swing_points=[ls, hd, rs],
                        upper_boundary=neck,
                        lower_boundary=hd["price"],
                        breakout_status=status,
                        confirmed=(status == "BREAKOUT_UP"),
                        invalidation_level=hd["price"],
                        explanation="Inverse shoulders symmetric above head",
                    )
                )

        # 5 & 6. Triple Top / Triple Bottom
        if len(highs) >= 3:
            h1, h2, h3 = highs[-3], highs[-2], highs[-1]
            if near(h1["price"], h2["price"]) and near(h2["price"], h3["price"]):
                upper = max(h1["price"], h2["price"], h3["price"])
                lower = min((x["price"] for x in lows[-2:]), default=upper * 0.99)
                status = "BREAKDOWN_DOWN" if last_close < lower else "FORMING"
                formations.append(
                    ChartFormationDetection(
                        formation_name="TRIPLE_TOP",
                        symbol=sym,
                        timeframe=tf,
                        start_timestamp_utc=candles[h1["index"]].timestamp_utc,
                        end_timestamp_utc=end_ts,
                        swing_points=[h1, h2, h3],
                        upper_boundary=upper,
                        lower_boundary=lower,
                        breakout_status=status,
                        confirmed=(status == "BREAKDOWN_DOWN"),
                        invalidation_level=upper,
                        explanation="Three equal-level swing highs",
                    )
                )

        if len(lows) >= 3:
            l1, l2, l3 = lows[-3], lows[-2], lows[-1]
            if near(l1["price"], l2["price"]) and near(l2["price"], l3["price"]):
                lower = min(l1["price"], l2["price"], l3["price"])
                upper = max((x["price"] for x in highs[-2:]), default=lower * 1.01)
                status = "BREAKOUT_UP" if last_close > upper else "FORMING"
                formations.append(
                    ChartFormationDetection(
                        formation_name="TRIPLE_BOTTOM",
                        symbol=sym,
                        timeframe=tf,
                        start_timestamp_utc=candles[l1["index"]].timestamp_utc,
                        end_timestamp_utc=end_ts,
                        swing_points=[l1, l2, l3],
                        upper_boundary=upper,
                        lower_boundary=lower,
                        breakout_status=status,
                        confirmed=(status == "BREAKOUT_UP"),
                        invalidation_level=lower,
                        explanation="Three equal-level swing lows",
                    )
                )

        # 7–11 & 14. Triangles, Wedges & Rectangle from last 2 highs & last 2 lows
        if len(highs) >= 2 and len(lows) >= 2:
            h_prev, h_cur = highs[-2], highs[-1]
            l_prev, l_cur = lows[-2], lows[-1]
            h_flat = near(h_prev["price"], h_cur["price"])
            l_flat = near(l_prev["price"], l_cur["price"])
            h_rising = h_cur["price"] > h_prev["price"] and not h_flat
            h_falling = h_cur["price"] < h_prev["price"] and not h_flat
            l_rising = l_cur["price"] > l_prev["price"] and not l_flat
            l_falling = l_cur["price"] < l_prev["price"] and not l_flat

            upper = max(h_prev["price"], h_cur["price"])
            lower = min(l_prev["price"], l_cur["price"])
            start_idx = min(h_prev["index"], l_prev["index"])

            name: str | None = None
            if h_flat and l_rising:
                name = "ASCENDING_TRIANGLE"
            elif l_flat and h_falling:
                name = "DESCENDING_TRIANGLE"
            elif h_falling and l_rising:
                name = "SYMMETRICAL_TRIANGLE"
            elif (
                h_rising
                and l_rising
                and (h_cur["price"] - h_prev["price"]) < (l_cur["price"] - l_prev["price"])
            ):
                name = "RISING_WEDGE"
            elif (
                h_falling
                and l_falling
                and (l_prev["price"] - l_cur["price"]) < (h_prev["price"] - h_cur["price"])
            ):
                name = "FALLING_WEDGE"
            elif h_flat and l_flat:
                name = "RECTANGLE_CONSOLIDATION"

            if name is not None:
                status = (
                    "BREAKOUT_UP"
                    if last_close > upper
                    else ("BREAKDOWN_DOWN" if last_close < lower else "FORMING")
                )
                formations.append(
                    ChartFormationDetection(
                        formation_name=name,
                        symbol=sym,
                        timeframe=tf,
                        start_timestamp_utc=candles[start_idx]["timestamp_utc"]
                        if isinstance(candles[start_idx], dict)
                        else candles[start_idx].timestamp_utc,
                        end_timestamp_utc=end_ts,
                        swing_points=[h_prev, h_cur, l_prev, l_cur],
                        upper_boundary=upper,
                        lower_boundary=lower,
                        breakout_status=status,
                        confirmed=(status in {"BREAKOUT_UP", "BREAKDOWN_DOWN"}),
                        invalidation_level=lower if status == "BREAKOUT_UP" else upper,
                        explanation=(
                            f"{name.replace('_', ' ').title()} between {lower:.5f} and {upper:.5f}"
                        ),
                    )
                )

        # 12 & 13. Bullish Flag / Bearish Flag (impulse + tight counter-channel)
        if n >= 20:
            pole_move = (candles[-10].close - candles[-20].close) / max(candles[-20].close, 1e-12)
            flag_high = max(c.high for c in candles[-10:-1])
            flag_low = min(c.low for c in candles[-10:-1])
            flag_range = (flag_high - flag_low) / max(flag_low, 1e-12)
            if pole_move > 0.015 and flag_range < abs(pole_move) * 0.6:
                status = "BREAKOUT_UP" if last_close > flag_high else "FORMING"
                formations.append(
                    ChartFormationDetection(
                        formation_name="BULLISH_FLAG",
                        symbol=sym,
                        timeframe=tf,
                        start_timestamp_utc=candles[-20].timestamp_utc,
                        end_timestamp_utc=end_ts,
                        upper_boundary=flag_high,
                        lower_boundary=flag_low,
                        breakout_status=status,
                        confirmed=(status == "BREAKOUT_UP"),
                        invalidation_level=flag_low,
                        explanation=f"Bullish pole +{pole_move * 100:.2f}% followed by tight flag",
                    )
                )
            elif pole_move < -0.015 and flag_range < abs(pole_move) * 0.6:
                status = "BREAKDOWN_DOWN" if last_close < flag_low else "FORMING"
                formations.append(
                    ChartFormationDetection(
                        formation_name="BEARISH_FLAG",
                        symbol=sym,
                        timeframe=tf,
                        start_timestamp_utc=candles[-20].timestamp_utc,
                        end_timestamp_utc=end_ts,
                        upper_boundary=flag_high,
                        lower_boundary=flag_low,
                        breakout_status=status,
                        confirmed=(status == "BREAKDOWN_DOWN"),
                        invalidation_level=flag_high,
                        explanation=f"Bearish pole {pole_move * 100:.2f}% followed by tight flag",
                    )
                )

        return formations

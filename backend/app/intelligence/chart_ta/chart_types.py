"""12 Chart Types & Alternative Chart Representation Builders (M03 / M04).

Clearly tags transformed representations (is_transformed=True) so they are never
confused with authoritative broker OHLC prices.
"""

from app.intelligence.chart_ta.models import ChartType, TransformedBar
from app.market_data.models import NormalizedCandle, NormalizedTick

CHART_TYPE_CATALOG: list[dict[str, object]] = [
    {
        "type": ChartType.CANDLESTICK,
        "is_transformed": False,
        "description": "Standard OHLC Candlestick",
    },
    {"type": ChartType.OHLC_BAR, "is_transformed": False, "description": "Standard OHLC Bar"},
    {"type": ChartType.HOLLOW_CANDLE, "is_transformed": False, "description": "Hollow Candlestick"},
    {"type": ChartType.LINE, "is_transformed": False, "description": "Close Line Chart"},
    {"type": ChartType.AREA, "is_transformed": False, "description": "Filled Area Close Chart"},
    {"type": ChartType.BASELINE, "is_transformed": False, "description": "Baseline Close Chart"},
    {"type": ChartType.HISTOGRAM, "is_transformed": False, "description": "Volume/Value Histogram"},
    {
        "type": ChartType.HEIKIN_ASHI,
        "is_transformed": True,
        "description": "Smoothed Heikin Ashi Candles",
    },
    {"type": ChartType.RENKO, "is_transformed": True, "description": "Fixed-Brick Renko Chart"},
    {
        "type": ChartType.POINT_AND_FIGURE,
        "is_transformed": True,
        "description": "Point & Figure X/O Columns",
    },
    {"type": ChartType.RANGE_BAR, "is_transformed": True, "description": "Fixed Price-Range Bars"},
    {"type": ChartType.TICK_BAR, "is_transformed": True, "description": "Fixed Tick-Count Bars"},
    {"type": ChartType.KAGI, "is_transformed": True, "description": "Kagi Reversal Line Chart"},
]


def build_heikin_ashi(candles: list[NormalizedCandle]) -> list[TransformedBar]:
    """Construct Heikin Ashi bars from authoritative broker OHLC."""
    if not candles:
        return []
    bars: list[TransformedBar] = []
    prev_ha_open = (candles[0].open + candles[0].close) / 2.0
    prev_ha_close = (candles[0].open + candles[0].high + candles[0].low + candles[0].close) / 4.0

    for i, c in enumerate(candles):
        ha_close = (c.open + c.high + c.low + c.close) / 4.0
        ha_open = (c.open + c.close) / 2.0 if i == 0 else (prev_ha_open + prev_ha_close) / 2.0
        ha_high = max(c.high, ha_open, ha_close)
        ha_low = min(c.low, ha_open, ha_close)
        bars.append(
            TransformedBar(
                chart_type=ChartType.HEIKIN_ASHI,
                timestamp_utc=c.timestamp_utc,
                open=round(ha_open, 6),
                high=round(ha_high, 6),
                low=round(ha_low, 6),
                close=round(ha_close, 6),
                volume=c.tick_volume,
                brick_direction=1 if ha_close >= ha_open else -1,
                is_transformed=True,
            )
        )
        prev_ha_open, prev_ha_close = ha_open, ha_close
    return bars


def build_renko(
    candles: list[NormalizedCandle], brick_size: float | None = None
) -> list[TransformedBar]:
    """Construct Renko bricks from closing prices."""
    if not candles:
        return []
    if brick_size is None or brick_size <= 0:
        avg_range = sum(c.high - c.low for c in candles) / len(candles)
        brick_size = max(avg_range * 0.5, 1e-5)

    bars: list[TransformedBar] = []
    ref = candles[0].close
    for c in candles[1:]:
        diff = c.close - ref
        while abs(diff) >= brick_size:
            direction = 1 if diff > 0 else -1
            new_close = ref + direction * brick_size
            bars.append(
                TransformedBar(
                    chart_type=ChartType.RENKO,
                    timestamp_utc=c.timestamp_utc,
                    open=round(ref, 6),
                    high=round(max(ref, new_close), 6),
                    low=round(min(ref, new_close), 6),
                    close=round(new_close, 6),
                    volume=c.tick_volume,
                    brick_direction=direction,
                    is_transformed=True,
                )
            )
            ref = new_close
            diff = c.close - ref
    return bars


def build_point_and_figure(
    candles: list[NormalizedCandle],
    box_size: float | None = None,
    reversal_boxes: int = 3,
) -> list[TransformedBar]:
    """Construct Point & Figure X/O columns."""
    if not candles:
        return []
    if box_size is None or box_size <= 0:
        avg_range = sum(c.high - c.low for c in candles) / len(candles)
        box_size = max(avg_range * 0.5, 1e-5)

    cols: list[TransformedBar] = []
    direction = 1
    col_open = candles[0].close
    col_extreme = candles[0].close

    for c in candles[1:]:
        if direction == 1:
            if c.high >= col_extreme + box_size:
                col_extreme = c.high
            elif c.low <= col_extreme - reversal_boxes * box_size:
                cols.append(
                    TransformedBar(
                        chart_type=ChartType.POINT_AND_FIGURE,
                        timestamp_utc=c.timestamp_utc,
                        open=round(col_open, 6),
                        high=round(col_extreme, 6),
                        low=round(col_open, 6),
                        close=round(col_extreme, 6),
                        brick_direction=1,
                        is_transformed=True,
                    )
                )
                direction = -1
                col_open = col_extreme - box_size
                col_extreme = c.low
        else:
            if c.low <= col_extreme - box_size:
                col_extreme = c.low
            elif c.high >= col_extreme + reversal_boxes * box_size:
                cols.append(
                    TransformedBar(
                        chart_type=ChartType.POINT_AND_FIGURE,
                        timestamp_utc=c.timestamp_utc,
                        open=round(col_open, 6),
                        high=round(col_open, 6),
                        low=round(col_extreme, 6),
                        close=round(col_extreme, 6),
                        brick_direction=-1,
                        is_transformed=True,
                    )
                )
                direction = 1
                col_open = col_extreme + box_size
                col_extreme = c.high
    return cols


def build_range_bars(
    candles: list[NormalizedCandle], range_size: float | None = None
) -> list[TransformedBar]:
    """Construct Range Bars where each bar spans >= range_size."""
    if not candles:
        return []
    if range_size is None or range_size <= 0:
        avg_range = sum(c.high - c.low for c in candles) / len(candles)
        range_size = max(avg_range, 1e-5)

    bars: list[TransformedBar] = []
    cur_o = candles[0].open
    cur_h = candles[0].high
    cur_l = candles[0].low
    cur_v = candles[0].tick_volume

    for c in candles[1:]:
        cur_h = max(cur_h, c.high)
        cur_l = min(cur_l, c.low)
        cur_v += c.tick_volume
        if (cur_h - cur_l) >= range_size:
            bars.append(
                TransformedBar(
                    chart_type=ChartType.RANGE_BAR,
                    timestamp_utc=c.timestamp_utc,
                    open=round(cur_o, 6),
                    high=round(cur_h, 6),
                    low=round(cur_l, 6),
                    close=round(c.close, 6),
                    volume=cur_v,
                    is_transformed=True,
                )
            )
            cur_o = c.close
            cur_h = c.close
            cur_l = c.close
            cur_v = 0
    return bars


def build_tick_bars(ticks: list[NormalizedTick], ticks_per_bar: int = 10) -> list[TransformedBar]:
    """Construct fixed tick-count bars from normalized M01 ticks."""
    if not ticks or ticks_per_bar <= 0:
        return []
    bars: list[TransformedBar] = []
    for i in range(0, len(ticks), ticks_per_bar):
        chunk = [t for t in ticks[i : i + ticks_per_bar] if t.mid_price is not None]
        if not chunk:
            continue
        prices = [float(t.mid_price) for t in chunk]  # type: ignore[arg-type]
        bars.append(
            TransformedBar(
                chart_type=ChartType.TICK_BAR,
                timestamp_utc=chunk[-1].broker_timestamp_utc or chunk[-1].local_receipt_utc,
                open=round(prices[0], 6),
                high=round(max(prices), 6),
                low=round(min(prices), 6),
                close=round(prices[-1], 6),
                volume=len(chunk),
                is_transformed=True,
            )
        )
    return bars


def build_kagi(
    candles: list[NormalizedCandle], reversal_pct: float = 0.005
) -> list[TransformedBar]:
    """Construct Kagi reversal bars from authoritative broker OHLC closes."""
    if len(candles) < 2:
        return []
    bars: list[TransformedBar] = []
    anchor = candles[0].close
    direction = 1 if candles[1].close >= anchor else -1
    extreme = candles[1].close
    rev_dist = max(anchor * reversal_pct, 1e-6)

    for c in candles[1:]:
        px = c.close
        if direction == 1:
            if px >= extreme:
                extreme = px
            elif extreme - px >= rev_dist:
                bars.append(
                    TransformedBar(
                        chart_type=ChartType.KAGI,
                        timestamp_utc=c.timestamp_utc,
                        open=round(anchor, 6),
                        high=round(max(anchor, extreme), 6),
                        low=round(min(anchor, extreme), 6),
                        close=round(extreme, 6),
                        volume=c.tick_volume,
                        brick_direction=1,
                        is_transformed=True,
                    )
                )
                anchor = extreme
                direction = -1
                extreme = px
                rev_dist = max(anchor * reversal_pct, 1e-6)
        else:
            if px <= extreme:
                extreme = px
            elif px - extreme >= rev_dist:
                bars.append(
                    TransformedBar(
                        chart_type=ChartType.KAGI,
                        timestamp_utc=c.timestamp_utc,
                        open=round(anchor, 6),
                        high=round(max(anchor, extreme), 6),
                        low=round(min(anchor, extreme), 6),
                        close=round(extreme, 6),
                        volume=c.tick_volume,
                        brick_direction=-1,
                        is_transformed=True,
                    )
                )
                anchor = extreme
                direction = 1
                extreme = px
                rev_dist = max(anchor * reversal_pct, 1e-6)
    return bars

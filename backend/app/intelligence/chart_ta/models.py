"""Typed Pydantic v2 contracts for M03 + M04 Chart Intelligence & Technical Analysis."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class TrendDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class ChartType(StrEnum):
    """12 Chart Types (Master Blueprint Sec. 13.1)."""

    CANDLESTICK = "CANDLESTICK"
    OHLC_BAR = "OHLC_BAR"
    HOLLOW_CANDLE = "HOLLOW_CANDLE"
    LINE = "LINE"
    AREA = "AREA"
    BASELINE = "BASELINE"
    HISTOGRAM = "HISTOGRAM"
    HEIKIN_ASHI = "HEIKIN_ASHI"
    RENKO = "RENKO"
    POINT_AND_FIGURE = "POINT_AND_FIGURE"
    RANGE_BAR = "RANGE_BAR"
    TICK_BAR = "TICK_BAR"
    KAGI = "KAGI"


class IndicatorCategory(StrEnum):
    MOVING_AVERAGE = "MOVING_AVERAGE"
    MOMENTUM = "MOMENTUM"
    TREND = "TREND"
    VOLATILITY = "VOLATILITY"
    VOLUME = "VOLUME"
    LEVELS = "LEVELS"


class IndicatorResult(BaseModel):
    """Output of a single technical indicator calculation."""

    name: str
    category: IndicatorCategory
    params: dict[str, Any] = Field(default_factory=dict)
    min_lookback: int
    timeframe: str
    calculated_at_utc: datetime
    latest_value: float | None = None
    series: dict[str, list[float | None]] = Field(default_factory=dict)
    interpretation: TrendDirection = TrendDirection.NEUTRAL
    explanation: str = ""
    valid: bool = True


class ConfluenceResult(BaseModel):
    """Multi-indicator confluence evaluation."""

    timeframe: str
    overall_direction: TrendDirection
    confluence_score: float = Field(ge=0.0, le=100.0)
    bullish_count: int = 0
    bearish_count: int = 0
    neutral_count: int = 0
    conflicting: bool = False
    contributions: list[dict[str, Any]] = Field(default_factory=list)
    summary: str = ""


class CandlestickPatternDetection(BaseModel):
    """Detected candlestick pattern on closed bars (no lookahead)."""

    pattern_name: str
    category: str  # SINGLE | TWO_CANDLE | THREE_CANDLE
    symbol: str
    timeframe: str
    timestamp_utc: datetime
    candle_index: int
    direction: TrendDirection
    strength: float = Field(ge=0.0, le=1.0)
    ohlc_involved: list[dict[str, float]] = Field(default_factory=list)
    conditions: str = ""
    confirmed: bool = True
    validity_status: str = "VALID"


class ChartFormationDetection(BaseModel):
    """Detected chart formation using deterministic swing points (no lookahead)."""

    formation_name: str
    symbol: str
    timeframe: str
    start_timestamp_utc: datetime
    end_timestamp_utc: datetime
    swing_points: list[dict[str, Any]] = Field(default_factory=list)
    upper_boundary: float
    lower_boundary: float
    breakout_status: str  # FORMING | BREAKOUT_UP | BREAKDOWN_DOWN | INVALIDATED
    confirmed: bool = False
    invalidation_level: float
    explanation: str = ""


class SupportResistanceZone(BaseModel):
    """Detected support or resistance zone."""

    zone_type: str  # SUPPORT | RESISTANCE
    price_level: float
    zone_low: float
    zone_high: float
    touch_count: int
    strength_score: float = Field(ge=0.0, le=100.0)
    status: str = "ACTIVE"  # ACTIVE | BROKEN | RETESTED
    explanation: str = ""


class FibonacciAnalysisResult(BaseModel):
    """Fibonacci Retracement and Extension levels from confirmed swings."""

    direction: TrendDirection
    anchor_high: float
    anchor_low: float
    anchor_method: str
    retracement_levels: dict[str, float] = Field(default_factory=dict)
    extension_levels: dict[str, float] = Field(default_factory=dict)
    invalidated: bool = False
    explanation: str = ""


class ChartAnnotation(BaseModel):
    """Metadata-rich chart annotation for Lightweight Charts & PNG renderer."""

    annotation_type: str
    symbol: str
    timeframe: str
    start_time_utc: datetime | None = None
    end_time_utc: datetime | None = None
    price_level: float | None = None
    label: str = ""
    source: str = ""
    method: str = ""
    confirmed: bool = True


class TransformedBar(BaseModel):
    """Alternative chart representation bar (Heikin Ashi, Renko, P&F, Range, Tick)."""

    chart_type: ChartType
    timestamp_utc: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int = 0
    brick_direction: int | None = None
    is_transformed: bool = True


class ChartUnderstandingReport(BaseModel):
    """Deterministic Chart Understanding output covering all 22 skills."""

    symbol: str
    timeframe: str
    what_chart_shows: str
    supporting_data: list[str] = Field(default_factory=list)
    detected_patterns: list[str] = Field(default_factory=list)
    supporting_indicators: list[str] = Field(default_factory=list)
    conflicting_conditions: list[str] = Field(default_factory=list)
    confirmed: bool = True
    unavailable_information: list[str] = Field(default_factory=list)
    skills_evaluated: list[str] = Field(default_factory=list)


class FeatureDictionary(BaseModel):
    """Versioned M03/M04 feature dictionary consumed by M11 (AI) & M12 (Strategies)."""

    schema_version: str = "1.0.0"
    symbol: str
    timeframe: str
    candle_timestamp_utc: datetime
    calculated_at_utc: datetime
    indicator_values: dict[str, float | None] = Field(default_factory=dict)
    indicator_conditions: dict[str, str] = Field(default_factory=dict)
    trend_classification: TrendDirection = TrendDirection.NEUTRAL
    momentum_classification: TrendDirection = TrendDirection.NEUTRAL
    volatility_metrics: dict[str, float | None] = Field(default_factory=dict)
    volume_metrics: dict[str, float | None] = Field(default_factory=dict)
    candlestick_patterns: list[CandlestickPatternDetection] = Field(default_factory=list)
    chart_formations: list[ChartFormationDetection] = Field(default_factory=list)
    support_levels: list[SupportResistanceZone] = Field(default_factory=list)
    resistance_levels: list[SupportResistanceZone] = Field(default_factory=list)
    fibonacci: FibonacciAnalysisResult | None = None
    multi_timeframe_confluence: dict[str, Any] = Field(default_factory=dict)
    data_quality: str = "VALID"
    source_bars_count: int = 0

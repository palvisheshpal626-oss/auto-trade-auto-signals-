"""Standardized Typed Data Models for M05 Price Action & M06 Smart Money Concepts."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from app.intelligence.chart_ta.models import TrendDirection


class StructureTier(StrEnum):
    INTERNAL = "INTERNAL"
    EXTERNAL = "EXTERNAL"


class SwingType(StrEnum):
    HIGH = "HIGH"
    LOW = "LOW"


class StructureLabel(StrEnum):
    HH = "HH"
    HL = "HL"
    LH = "LH"
    LL = "LL"


class ConfirmationState(StrEnum):
    CONFIRMED = "CONFIRMED"
    DEVELOPING = "DEVELOPING"


class MitigationState(StrEnum):
    FRESH = "FRESH"
    TOUCHED = "TOUCHED"
    PARTIALLY_MITIGATED = "PARTIALLY_MITIGATED"
    FULLY_MITIGATED = "FULLY_MITIGATED"
    INVALIDATED = "INVALIDATED"


class SMCZoneType(StrEnum):
    ORDER_BLOCK = "ORDER_BLOCK"
    FVG = "FVG"
    IFVG = "IFVG"
    BREAKER_BLOCK = "BREAKER_BLOCK"
    MITIGATION_BLOCK = "MITIGATION_BLOCK"
    LIQUIDITY_POOL = "LIQUIDITY_POOL"
    PREMIUM_DISCOUNT = "PREMIUM_DISCOUNT"


class SwingPoint(BaseModel):
    """Confirmed or developing fractal swing high/low (zero lookahead)."""

    swing_id: str
    symbol: str
    timeframe: str
    tier: StructureTier
    swing_type: SwingType
    structure_label: StructureLabel | None = None
    price: float
    candle_timestamp_utc: datetime
    confirmation_timestamp_utc: datetime
    candle_index: int
    confirmation_index: int
    strength: int
    confirmation_state: ConfirmationState


class StructureEvent(BaseModel):
    """BOS, CHoCH, or MSS structural event."""

    event_id: str
    event_type: str  # BOS | CHOCH | MSS
    symbol: str
    timeframe: str
    tier: StructureTier
    direction: TrendDirection
    previous_trend: TrendDirection
    broken_level: float
    breakout_price: float
    event_timestamp_utc: datetime
    confirmation_timestamp_utc: datetime
    confirmation_method: str  # CLOSE | WICK
    displacement_confirmed: bool = False
    retest_status: str = "NONE"  # NONE | RETESTED
    invalidation_status: str = "VALID"  # VALID | INVALIDATED
    evidence: str = ""
    source_candle_index: int


class SMCZone(BaseModel):
    """Standardized SMC Zone Object consumed by M12 and Dashboard (Prompt Sec. 23)."""

    zone_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str
    zone_type: SMCZoneType
    direction: TrendDirection
    tier: StructureTier = StructureTier.EXTERNAL
    upper_price: float
    lower_price: float
    midpoint: float
    created_at_utc: datetime
    updated_at_utc: datetime
    source_candle_indices: list[int] = Field(default_factory=list)
    source_event_id: str | None = None
    confirmation_state: ConfirmationState = ConfirmationState.CONFIRMED
    mitigation_state: MitigationState = MitigationState.FRESH
    invalidation_level: float | None = None
    fill_percentage: float = 0.0
    retest_count: int = 0
    mtf_alignment: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class LiquidityPool(BaseModel):
    """Price-derived liquidity level (not confirmed resting institutional orders)."""

    pool_id: str
    symbol: str
    timeframe: str
    side: str  # BUY_SIDE | SELL_SIDE
    pool_type: str  # EQUAL_HIGHS | EQUAL_LOWS | SWING | PDH | PDL | PWH | PWL | SESSION
    price_level: float
    touch_count: int = 1
    status: str = "UNSWEPT"  # UNSWEPT | SWEPT | INVALIDATED
    created_at_utc: datetime
    swept_at_utc: datetime | None = None
    note: str = "Price-derived liquidity pool (not confirmed exchange order book)."


class LiquiditySweepEvent(BaseModel):
    """Detected liquidity sweep with rejection/confirmation state."""

    sweep_id: str
    symbol: str
    timeframe: str
    side: str  # BUY_SIDE_SWEEP | SELL_SIDE_SWEEP
    liquidity_level: float
    wick_extreme: float
    close_price: float
    event_timestamp_utc: datetime
    sweep_status: str  # CONFIRMED_SWEEP | POTENTIAL_SWEEP | FAILED_SWEEP | SWEEP_NO_REVERSAL
    displacement_after: bool = False
    reason: str = ""


class DealingRange(BaseModel):
    """Premium, Discount, and 50% Equilibrium dealing range from confirmed swings."""

    symbol: str
    timeframe: str
    tier: StructureTier
    range_high: float
    range_low: float
    equilibrium: float
    current_price: float
    current_zone: str  # PREMIUM | DISCOUNT | EQUILIBRIUM
    subdivisions: dict[str, float] = Field(default_factory=dict)
    invalidated: bool = False
    anchor_description: str = ""


class InducementEvent(BaseModel):
    """Algorithmic inducement interpretation from minor internal liquidity."""

    inducement_id: str
    symbol: str
    timeframe: str
    level: float
    direction: TrendDirection
    event_timestamp_utc: datetime
    confirmation_status: str
    associated_structure_event_id: str | None = None


class DisplacementEvent(BaseModel):
    """ATR-relative directional price displacement."""

    symbol: str
    timeframe: str
    candle_index: int
    timestamp_utc: datetime
    direction: TrendDirection
    body_to_atr_ratio: float
    strength: str  # STRONG | MODERATE | WEAK
    evidence: str = ""


class SessionRange(BaseModel):
    """DST-aware trading session range stored in UTC."""

    session_name: str  # ASIAN | LONDON | NEW_YORK
    date_utc: str
    start_utc: datetime
    end_utc: datetime
    high: float
    low: float
    open_price: float
    close_price: float
    range_size: float
    breakout_status: str = "INSIDE"  # INSIDE | HIGH_BROKEN | LOW_BROKEN | BOTH_SWEPT

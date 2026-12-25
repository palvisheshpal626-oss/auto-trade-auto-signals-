"""Standardized Typed Data Contracts for M07 Buyer/Seller & M08 Order Flow Engine."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from app.intelligence.chart_ta.models import TrendDirection


class DataProvenance(StrEnum):
    """Explicit data provenance tag (Master Blueprint Sec. 3.1 & 5)."""

    BROKER_DOM = "BROKER_DOM"
    ESTIMATED_TICK_FLOW = "ESTIMATED_TICK_FLOW"
    EXCHANGE_TRADE_FLOW = "EXCHANGE_TRADE_FLOW"
    UNAVAILABLE = "UNAVAILABLE"


class AggressorSide(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    UNKNOWN = "UNKNOWN"


class PressureState(StrEnum):
    BULLISH_PRESSURE = "BULLISH_PRESSURE"
    BEARISH_PRESSURE = "BEARISH_PRESSURE"
    BALANCED = "BALANCED"
    CONFLICTING_FLOW = "CONFLICTING_FLOW"
    UNAVAILABLE = "UNAVAILABLE"


class ClassifiedTick(BaseModel):
    tick_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str = "TICK"
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    bid: float | None = None
    ask: float | None = None
    mid_price: float | None = None
    trade_price: float | None = None
    trade_volume: float = 0.0
    classification: AggressorSide = AggressorSide.UNKNOWN
    classification_method: str
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.ESTIMATED_TICK_FLOW
    validity_status: str = "VALID"


class AggressorFlow(BaseModel):
    flow_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    aggressive_buy_volume: float = 0.0
    aggressive_sell_volume: float = 0.0
    unclassified_volume: float = 0.0
    total_classified_volume: float = 0.0
    buy_sell_ratio: float | None = None
    pressure_state: PressureState = PressureState.BALANCED
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.ESTIMATED_TICK_FLOW
    calculation_method: str = "TICK_AGGRESSOR_AGGREGATION"
    validity_status: str = "VALID"


class VolumeDelta(BaseModel):
    delta_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    buy_volume: float = 0.0
    sell_volume: float = 0.0
    net_delta: float = 0.0
    delta_pct: float = 0.0
    delta_change: float = 0.0
    delta_acceleration: float = 0.0
    volume_unit: str = "TICK_VOLUME_ESTIMATE"
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.ESTIMATED_TICK_FLOW
    calculation_method: str = "BUY_MINUS_SELL"
    validity_status: str = "VALID"


class CumulativeVolumeDelta(BaseModel):
    cvd_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str
    mode: str  # SESSION | DAILY | ROLLING | ANCHORED
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    current_cvd: float = 0.0
    cvd_high: float = 0.0
    cvd_low: float = 0.0
    cvd_slope: float = 0.0
    price_cvd_relationship: str = "NEUTRAL"
    series: list[dict[str, Any]] = Field(default_factory=list)
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.ESTIMATED_TICK_FLOW
    calculation_method: str = "CUMSUM_NET_DELTA"
    validity_status: str = "VALID"


class PriceLevelVolume(BaseModel):
    price_level: float
    buy_volume: float = 0.0
    sell_volume: float = 0.0
    unclassified_volume: float = 0.0
    total_volume: float = 0.0
    delta: float = 0.0
    in_value_area: bool = False
    is_hvn: bool = False
    is_lvn: bool = False


class VolumeProfile(BaseModel):
    profile_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str
    profile_type: str  # SESSION | DAILY | FIXED_RANGE | DEVELOPING
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    poc: float | None = None
    vah: float | None = None
    val: float | None = None
    total_volume: float = 0.0
    bin_size: float = 0.0
    value_area_pct: float = 0.70
    levels: list[PriceLevelVolume] = Field(default_factory=list)
    hvn_levels: list[float] = Field(default_factory=list)
    lvn_levels: list[float] = Field(default_factory=list)
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.ESTIMATED_TICK_FLOW
    calculation_method: str = "POC_EXPANSION_70PCT"
    validity_status: str = "VALID"


class FootprintImbalance(BaseModel):
    imbalance_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str
    price_level: float
    side: str  # BUY_IMBALANCE | SELL_IMBALANCE
    buy_volume: float
    sell_volume: float
    delta: float
    imbalance_ratio: float
    is_stacked: bool = False
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.ESTIMATED_TICK_FLOW
    calculation_method: str = "DIAGONAL_OR_LEVEL_RATIO"
    validity_status: str = "VALID"


class FootprintBar(BaseModel):
    footprint_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    open: float
    high: float
    low: float
    close: float
    total_volume: float = 0.0
    net_delta: float = 0.0
    levels: list[PriceLevelVolume] = Field(default_factory=list)
    imbalances: list[FootprintImbalance] = Field(default_factory=list)
    stacked_imbalance_count: int = 0
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.ESTIMATED_TICK_FLOW
    calculation_method: str = "PRICE_LEVEL_FOOTPRINT"
    validity_status: str = "VALID"


class AbsorptionEvent(BaseModel):
    absorption_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str
    price_level: float
    direction: TrendDirection
    relevant_volume: float
    delta: float
    price_movement: float
    status: str  # POTENTIAL_ABSORPTION | CONFIRMED_ABSORPTION | WEAK_ABSORPTION
    evidence: str = ""
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.ESTIMATED_TICK_FLOW
    calculation_method: str = "HIGH_VOL_LOW_PROGRESS_VS_ATR"
    validity_status: str = "VALID"


class DeltaDivergence(BaseModel):
    divergence_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str
    divergence_type: str  # BULLISH_REGULAR | BEARISH_REGULAR | BULLISH_HIDDEN | BEARISH_HIDDEN
    price_swing_1: float
    price_swing_2: float
    cvd_swing_1: float
    cvd_swing_2: float
    confirmed: bool = True
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.ESTIMATED_TICK_FLOW
    calculation_method: str = "CONFIRMED_SWING_VS_CVD"
    validity_status: str = "VALID"


class DOMImbalance(BaseModel):
    imbalance_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str = "DOM"
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    available: bool = False
    total_bid_depth: float = 0.0
    total_ask_depth: float = 0.0
    bid_ask_ratio: float | None = None
    imbalance_pct: float = 0.0
    spread: float | None = None
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.UNAVAILABLE
    calculation_method: str = "BROKER_DOM_DEPTH_RATIO"
    validity_status: str = "UNAVAILABLE"
    note: str = ""


class LiquidityWall(BaseModel):
    wall_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str = "DOM"
    side: str  # POTENTIAL_BID_WALL | POTENTIAL_ASK_WALL
    price_level: float
    size: float
    relative_size_ratio: float
    persistence_status: str  # PERSISTENT | TEMPORARY | REMOVED
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.BROKER_DOM
    calculation_method: str = "MEDIAN_DEPTH_MULTIPLIER"
    validity_status: str = "VALID"


class DOMSweep(BaseModel):
    sweep_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str = "DOM"
    side: str
    price_level: float
    removed_size: float
    sweep_status: str  # POTENTIAL_SWEEP | LIQUIDITY_WITHDRAWAL | UNVERIFIED
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.BROKER_DOM
    calculation_method: str = "DOM_SNAPSHOT_DIFF"
    validity_status: str = "VALID"
    note: str = (
        "Removed limit orders may reflect cancellation/modification, not guaranteed execution."
    )


class SpoofingHeuristicEvent(BaseModel):
    event_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str = "DOM"
    price_level: float
    observed_size_change: float
    interval_seconds: float
    heuristic_score: float = Field(ge=0.0, le=100.0)
    evidence: str
    limitation_note: str = (
        "Heuristic anomaly detection only; does not establish participant identity or intent."
    )
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    data_source: str = "MT5"
    data_provenance: DataProvenance = DataProvenance.BROKER_DOM
    calculation_method: str = "RAPID_FLASH_HEURISTIC"
    validity_status: str = "VALID"


class OrderFlowSummary(BaseModel):
    summary_id: str
    symbol: str
    instrument_category: str = "FOREX"
    timeframe: str
    event_timestamp_utc: datetime
    calculation_timestamp_utc: datetime
    aggressor_flow: AggressorFlow
    volume_delta: VolumeDelta
    cvd: CumulativeVolumeDelta
    volume_profile: VolumeProfile | None = None
    dom_imbalance: DOMImbalance
    absorption_count: int = 0
    divergence_count: int = 0
    data_source: str = "MT5"
    data_provenance: DataProvenance
    calculation_method: str = "M07_M08_INTEGRATED"
    validity_status: str = "VALID"
    missing_information: list[str] = Field(default_factory=list)

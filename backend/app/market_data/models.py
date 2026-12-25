"""Typed Pydantic v2 data contracts for M01 Market Data Engine.

All downstream modules (M02–M24) consume these normalized models without
depending on MetaTrader 5's internal C-struct/namedtuple formats.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class DataValidityStatus(StrEnum):
    """Explicit data quality & validation status for ticks, candles, and symbols."""

    VALID = "VALID"
    STALE = "STALE"
    INVALID_PRICE = "INVALID_PRICE"
    INVALID_SPREAD = "INVALID_SPREAD"
    INVALID_OHLC = "INVALID_OHLC"
    DUPLICATE = "DUPLICATE"
    OUT_OF_ORDER = "OUT_OF_ORDER"
    GAP_DETECTED = "GAP_DETECTED"
    INVALID_METADATA = "INVALID_METADATA"
    UNAVAILABLE = "UNAVAILABLE"


class InstrumentCategory(StrEnum):
    """Normalized instrument classification."""

    FOREX = "FOREX"
    CRYPTO = "CRYPTO"
    METALS = "METALS"
    INDICES = "INDICES"
    OTHER = "OTHER"


class DOMAvailability(StrEnum):
    """Distinguishes real broker-provided DOM from unavailable DOM."""

    BROKER_DOM = "BROKER_DOM"
    UNAVAILABLE = "UNAVAILABLE"


class TimeframeInfo(BaseModel):
    """Metadata for a supported MT5 timeframe."""

    code: str
    seconds: int
    mt5_constant_name: str
    description: str


# All 21 required MT5 timeframes
SUPPORTED_TIMEFRAMES: dict[str, TimeframeInfo] = {
    "M1": TimeframeInfo(
        code="M1", seconds=60, mt5_constant_name="TIMEFRAME_M1", description="1 Minute"
    ),
    "M2": TimeframeInfo(
        code="M2", seconds=120, mt5_constant_name="TIMEFRAME_M2", description="2 Minutes"
    ),
    "M3": TimeframeInfo(
        code="M3", seconds=180, mt5_constant_name="TIMEFRAME_M3", description="3 Minutes"
    ),
    "M4": TimeframeInfo(
        code="M4", seconds=240, mt5_constant_name="TIMEFRAME_M4", description="4 Minutes"
    ),
    "M5": TimeframeInfo(
        code="M5", seconds=300, mt5_constant_name="TIMEFRAME_M5", description="5 Minutes"
    ),
    "M6": TimeframeInfo(
        code="M6", seconds=360, mt5_constant_name="TIMEFRAME_M6", description="6 Minutes"
    ),
    "M10": TimeframeInfo(
        code="M10", seconds=600, mt5_constant_name="TIMEFRAME_M10", description="10 Minutes"
    ),
    "M12": TimeframeInfo(
        code="M12", seconds=720, mt5_constant_name="TIMEFRAME_M12", description="12 Minutes"
    ),
    "M15": TimeframeInfo(
        code="M15", seconds=900, mt5_constant_name="TIMEFRAME_M15", description="15 Minutes"
    ),
    "M20": TimeframeInfo(
        code="M20", seconds=1200, mt5_constant_name="TIMEFRAME_M20", description="20 Minutes"
    ),
    "M30": TimeframeInfo(
        code="M30", seconds=1800, mt5_constant_name="TIMEFRAME_M30", description="30 Minutes"
    ),
    "H1": TimeframeInfo(
        code="H1", seconds=3600, mt5_constant_name="TIMEFRAME_H1", description="1 Hour"
    ),
    "H2": TimeframeInfo(
        code="H2", seconds=7200, mt5_constant_name="TIMEFRAME_H2", description="2 Hours"
    ),
    "H3": TimeframeInfo(
        code="H3", seconds=10800, mt5_constant_name="TIMEFRAME_H3", description="3 Hours"
    ),
    "H4": TimeframeInfo(
        code="H4", seconds=14400, mt5_constant_name="TIMEFRAME_H4", description="4 Hours"
    ),
    "H6": TimeframeInfo(
        code="H6", seconds=21600, mt5_constant_name="TIMEFRAME_H6", description="6 Hours"
    ),
    "H8": TimeframeInfo(
        code="H8", seconds=28800, mt5_constant_name="TIMEFRAME_H8", description="8 Hours"
    ),
    "H12": TimeframeInfo(
        code="H12", seconds=43200, mt5_constant_name="TIMEFRAME_H12", description="12 Hours"
    ),
    "D1": TimeframeInfo(
        code="D1", seconds=86400, mt5_constant_name="TIMEFRAME_D1", description="1 Day"
    ),
    "W1": TimeframeInfo(
        code="W1", seconds=604800, mt5_constant_name="TIMEFRAME_W1", description="1 Week"
    ),
    "MN1": TimeframeInfo(
        code="MN1", seconds=2592000, mt5_constant_name="TIMEFRAME_MN1", description="1 Month"
    ),
}


class NormalizedSymbol(BaseModel):
    """Normalized broker instrument specification."""

    broker_symbol: str
    internal_symbol: str
    category: InstrumentCategory
    description: str = ""
    path: str = ""
    currency_base: str = ""
    currency_profit: str = ""
    currency_margin: str = ""
    digits: int = 5
    point: float = 0.00001
    tick_size: float = 0.00001
    tick_value: float = 0.0
    contract_size: float = 100000.0
    volume_min: float = 0.01
    volume_max: float = 100.0
    volume_step: float = 0.01
    trade_mode: int = 0
    execution_mode: int = 0
    filling_mode: int = 0
    calc_mode: int = 0
    spread: int = 0
    spread_float: bool = True
    visible: bool = False
    select: bool = False
    bid: float | None = None
    ask: float | None = None
    last: float | None = None
    availability_status: str = "AVAILABLE"
    data_source: str = "MT5"
    validity_status: DataValidityStatus = DataValidityStatus.VALID


class NormalizedTick(BaseModel):
    """Normalized real-time or historical tick record."""

    broker_symbol: str
    internal_symbol: str
    bid: float | None = None
    ask: float | None = None
    last: float | None = None
    volume: float = 0.0
    volume_real: float | None = None
    flags: int = 0
    broker_timestamp_utc: datetime | None = None
    broker_time_msc: int | None = None
    local_receipt_utc: datetime
    spread: float | None = None
    mid_price: float | None = None
    freshness_seconds: float | None = None
    data_source: str = "MT5"
    validity_status: DataValidityStatus = DataValidityStatus.VALID
    rejection_reasons: list[str] = Field(default_factory=list)


class NormalizedCandle(BaseModel):
    """Normalized OHLCV candle record."""

    broker_symbol: str
    internal_symbol: str
    timeframe: str
    timestamp_utc: datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: int = 0
    real_volume: int | None = None
    spread: int | None = None
    data_source: str = "MT5"
    validity_status: DataValidityStatus = DataValidityStatus.VALID
    rejection_reasons: list[str] = Field(default_factory=list)


class DOMLevel(BaseModel):
    """Single price/volume level in broker Market Depth."""

    price: float
    volume: float
    volume_real: float | None = None


class NormalizedDOM(BaseModel):
    """Normalized Market Depth (DOM) snapshot."""

    broker_symbol: str
    internal_symbol: str
    availability: DOMAvailability
    bids: list[DOMLevel] = Field(default_factory=list)
    asks: list[DOMLevel] = Field(default_factory=list)
    broker_timestamp_utc: datetime | None = None
    local_receipt_utc: datetime
    limitation_note: str | None = None
    data_source: str = "MT5"


class MarketDataMetrics(BaseModel):
    """Operational telemetry for M01 Market Data Engine."""

    ticks_received: int = 0
    ticks_accepted: int = 0
    ticks_rejected: int = 0
    stale_ticks: int = 0
    duplicate_ticks: int = 0
    candles_processed: int = 0
    candles_rejected: int = 0
    gaps_detected: int = 0
    connection_failures: int = 0
    symbols_discovered: int = 0
    last_processing_latency_ms: float = 0.0

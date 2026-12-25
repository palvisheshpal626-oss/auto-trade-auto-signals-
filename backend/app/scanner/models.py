"""Typed Pydantic v2 models for M02 Multi-Market Scanner."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.market_data.models import DataValidityStatus, InstrumentCategory


class ScannerStatus(StrEnum):
    """Mandatory scanner status classifications (Prompt Sec. 10)."""

    ACTIVE = "ACTIVE"
    WATCH = "WATCH"
    STALE = "STALE"
    WIDE_SPREAD = "WIDE_SPREAD"
    MARKET_CLOSED = "MARKET_CLOSED"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
    INVALID_DATA = "INVALID_DATA"
    UNTRADEABLE = "UNTRADEABLE"


class InstrumentSubCategory(StrEnum):
    """Forex and Crypto sub-classifications."""

    MAJOR = "MAJOR"
    MINOR = "MINOR"
    EXOTIC = "EXOTIC"
    BTC = "BTC"
    ETH = "ETH"
    ALT = "ALT"
    OTHER = "OTHER"


class ScannerFilterConfig(BaseModel):
    """Configurable market condition, freshness, and spread thresholds."""

    stale_threshold_sec: float = Field(default=5.0, ge=0.5, le=3600.0)
    forex_max_spread_points: float = Field(default=80.0, ge=1.0)
    crypto_max_spread_points: float = Field(default=15000.0, ge=1.0)
    other_max_spread_points: float = Field(default=500.0, ge=1.0)
    spread_spike_multiplier: float = Field(default=10.0, ge=1.5)
    watch_spread_ratio: float = Field(default=0.75, ge=0.1, le=1.0)
    abnormal_jump_pct: float = Field(default=5.0, ge=0.1)
    scan_interval_sec: float = Field(default=2.0, ge=0.25, le=300.0)
    max_symbols_per_scan: int = Field(default=250, ge=10, le=2000)


class RankingWeights(BaseModel):
    """Configurable normalized weights for market-quality ranking (not trade signals)."""

    freshness: float = Field(default=0.25, ge=0.0, le=1.0)
    spread_quality: float = Field(default=0.25, ge=0.0, le=1.0)
    availability: float = Field(default=0.15, ge=0.0, le=1.0)
    volatility: float = Field(default=0.15, ge=0.0, le=1.0)
    activity: float = Field(default=0.10, ge=0.0, le=1.0)
    completeness: float = Field(default=0.05, ge=0.0, le=1.0)
    priority: float = Field(default=0.05, ge=0.0, le=1.0)


class ScoreBreakdown(BaseModel):
    """Transparent component scores (0-100) for ranking explainability."""

    freshness_score: float = 0.0
    spread_score: float = 0.0
    availability_score: float = 0.0
    volatility_score: float = 0.0
    activity_score: float = 0.0
    completeness_score: float = 0.0
    priority_score: float = 0.0
    weighted_total: float = 0.0


class TimeframeAvailability(BaseModel):
    """M02-level timeframe data availability state (no indicators)."""

    timeframe: str
    available: bool = False
    latest_candle_utc: datetime | None = None
    stale: bool = True


class ScannerSnapshot(BaseModel):
    """Live scanned market condition and ranking entry for one instrument."""

    rank: int = 0
    broker_symbol: str
    internal_symbol: str
    category: InstrumentCategory
    sub_category: InstrumentSubCategory = InstrumentSubCategory.OTHER
    bid: float | None = None
    ask: float | None = None
    mid_price: float | None = None
    spread: float | None = None
    spread_points: float | None = None
    spread_baseline_points: float | None = None
    spread_condition: str = "UNKNOWN"
    price_movement_pct: float = 0.0
    volatility_pct: float = 0.0
    tick_updates_count: int = 0
    last_tick_utc: datetime | None = None
    local_receipt_utc: datetime | None = None
    freshness_seconds: float | None = None
    market_session: str = "UNKNOWN"
    broker_trade_allowed: bool = False
    data_quality_status: DataValidityStatus = DataValidityStatus.UNAVAILABLE
    latest_candle_utc: datetime | None = None
    available_timeframes: int = 0
    scanner_status: ScannerStatus = ScannerStatus.DATA_UNAVAILABLE
    is_tradable: bool = False
    rejection_reasons: list[str] = Field(default_factory=list)
    score_breakdown: ScoreBreakdown = Field(default_factory=ScoreBreakdown)
    ranking_score: float = 0.0
    pinned: bool = False
    provider: str = "mt5_broker_terminal"
    market: str = "MT5_BROKER"
    data_state: str = "DATA_UNAVAILABLE"
    volume_type: str = "UNAVAILABLE"
    candle_count: int = 0
    timeframes_analyzed: list[str] = Field(default_factory=list)
    indicator_status: str = "NOT_RUN"
    indicators_summary: dict[str, object] = Field(default_factory=dict)
    mtf_agreement: str = "UNKNOWN"
    mtf_conflicting: bool = False
    market_regime: str = "UNKNOWN"
    patterns_count: int = 0
    pattern_names: list[str] = Field(default_factory=list)
    signal_id: str | None = None
    signal_direction: str = "WAIT"
    signal_lifecycle: str | None = None
    signal_rejection_reasons: list[str] = Field(default_factory=list)
    execution_eligible: bool = False
    last_analysis_utc: str | None = None
    analysis_error: str | None = None


class Watchlist(BaseModel):
    """Persistent watchlist definition."""

    id: str
    name: str
    category_filter: InstrumentCategory | None = None
    symbols: list[str] = Field(default_factory=list)
    pinned_symbols: list[str] = Field(default_factory=list)
    is_default: bool = False
    created_at_utc: str
    updated_at_utc: str


class WatchlistCreate(BaseModel):
    """Request payload for creating a custom watchlist."""

    name: str = Field(min_length=1, max_length=64)
    symbols: list[str] = Field(default_factory=list)
    pinned_symbols: list[str] = Field(default_factory=list)


class WatchlistUpdate(BaseModel):
    """Request payload for updating a custom watchlist."""

    name: str | None = Field(default=None, min_length=1, max_length=64)
    symbols: list[str] | None = None
    pinned_symbols: list[str] | None = None


class ScannerCycleMetrics(BaseModel):
    """Performance and reliability metrics for M02 scan cycles."""

    cycle_count: int = 0
    last_cycle_start_utc: datetime | None = None
    last_cycle_end_utc: datetime | None = None
    last_scan_duration_ms: float = 0.0
    last_ranking_duration_ms: float = 0.0
    symbols_processed: int = 0
    symbols_failed: int = 0
    symbols_rejected: int = 0
    data_updates_processed: int = 0
    scheduler_running: bool = False
    last_error: str | None = None
    batch_number: int = 0
    batch_size: int = 0
    unique_scanned_count: int = 0
    remaining_in_universe: int = 0
    universe_cursor: int = 0
    last_scan_id: str | None = None
    selected_count: int = 0
    data_ok_count: int = 0
    data_failed_count: int = 0
    historical_available_count: int = 0
    analysis_completed_count: int = 0
    ta_analyzed_count: int = 0
    mtf_analyzed_count: int = 0
    patterns_detected_count: int = 0
    signals_generated_count: int = 0
    signals_rejected_count: int = 0
    ranked_opportunities_count: int = 0
    unsupported_count: int = 0
    failure_reasons: dict[str, int] = Field(default_factory=dict)


class ScannerOverview(BaseModel):
    """High-level summary for the Scanner Dashboard."""

    total_discovered: int = 0
    total_scanned: int = 0
    active_forex: int = 0
    active_crypto: int = 0
    stale_count: int = 0
    wide_spread_count: int = 0
    market_closed_count: int = 0
    untradeable_count: int = 0
    latest_scan_duration_ms: float = 0.0
    scheduler_running: bool = False
    timestamp_utc: datetime
    batch_number: int = 0
    batch_size: int = 0
    unique_scanned_count: int = 0
    remaining_in_universe: int = 0
    universe_cursor: int = 0
    tradable_count: int = 0
    last_scan_id: str | None = None
    selected_count: int = 0
    data_ok_count: int = 0
    data_failed_count: int = 0
    historical_available_count: int = 0
    analysis_completed_count: int = 0
    ta_analyzed_count: int = 0
    mtf_analyzed_count: int = 0
    patterns_detected_count: int = 0
    signals_generated_count: int = 0
    signals_rejected_count: int = 0
    ranked_opportunities_count: int = 0
    unsupported_count: int = 0
    failure_reasons: dict[str, int] = Field(default_factory=dict)
    coverage_funnel: dict[str, int] = Field(default_factory=dict)
    provider_summaries: list[dict[str, object]] = Field(default_factory=list)

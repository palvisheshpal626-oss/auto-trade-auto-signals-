"""Typed Pydantic v2 contracts for the Crypto Futures Intelligence Engine."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

PROVIDER_ID = "binance_futures_public"
CONTRACT_TYPE_TARGET = "PERPETUAL"
QUOTE_ASSET_TARGET = "USDT"
MARGIN_ASSET_TARGET = "USDT"
SUPPORTED_TIMEFRAMES: tuple[str, ...] = ("M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1")
TF_BINANCE_MAP: dict[str, str] = {
    "M1": "1m",
    "M5": "5m",
    "M15": "15m",
    "M30": "30m",
    "H1": "1h",
    "H4": "4h",
    "D1": "1d",
    "W1": "1w",
}
TF_SECONDS_MAP: dict[str, int] = {
    "M1": 60,
    "M5": 300,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
    "D1": 86400,
    "W1": 604800,
}


class LiquidityTier(StrEnum):
    TIER_1 = "TIER_1"
    TIER_2 = "TIER_2"
    TIER_3 = "TIER_3"


class MetricProvenance(StrEnum):
    EXCHANGE_REPORTED = "EXCHANGE_REPORTED"
    DERIVED = "DERIVED"
    UNAVAILABLE = "UNAVAILABLE"


class FuturesRegime(StrEnum):
    STRONG_UPTREND = "STRONG_UPTREND"
    UPTREND = "UPTREND"
    STRONG_DOWNTREND = "STRONG_DOWNTREND"
    DOWNTREND = "DOWNTREND"
    RANGING = "RANGING"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    LOW_VOLATILITY = "LOW_VOLATILITY"
    BREAKOUT = "BREAKOUT"
    REVERSAL = "REVERSAL"
    UNCERTAIN = "UNCERTAIN"


class FuturesSignalDirection(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"
    WAIT = "WAIT"


class FuturesSignalLifecycle(StrEnum):
    DETECTED = "DETECTED"
    ANALYSING = "ANALYSING"
    WAITING_FOR_CONFIRMATION = "WAITING_FOR_CONFIRMATION"
    VALIDATED = "VALIDATED"
    ACTIVE = "ACTIVE"
    TP1_HIT = "TP1_HIT"
    TP2_HIT = "TP2_HIT"
    SL_HIT = "SL_HIT"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    INVALIDATED = "INVALIDATED"
    REJECTED = "REJECTED"


ALLOWED_SIGNAL_TRANSITIONS: dict[FuturesSignalLifecycle, frozenset[FuturesSignalLifecycle]] = {
    FuturesSignalLifecycle.DETECTED: frozenset({
        FuturesSignalLifecycle.ANALYSING,
        FuturesSignalLifecycle.CANCELLED,
    }),
    FuturesSignalLifecycle.ANALYSING: frozenset({
        FuturesSignalLifecycle.WAITING_FOR_CONFIRMATION,
        FuturesSignalLifecycle.VALIDATED,
        FuturesSignalLifecycle.REJECTED,
        FuturesSignalLifecycle.INVALIDATED,
        FuturesSignalLifecycle.EXPIRED,
    }),
    FuturesSignalLifecycle.WAITING_FOR_CONFIRMATION: frozenset({
        FuturesSignalLifecycle.VALIDATED,
        FuturesSignalLifecycle.REJECTED,
        FuturesSignalLifecycle.EXPIRED,
        FuturesSignalLifecycle.INVALIDATED,
        FuturesSignalLifecycle.CANCELLED,
    }),
    FuturesSignalLifecycle.VALIDATED: frozenset({
        FuturesSignalLifecycle.ACTIVE,
        FuturesSignalLifecycle.REJECTED,
        FuturesSignalLifecycle.EXPIRED,
        FuturesSignalLifecycle.INVALIDATED,
        FuturesSignalLifecycle.CANCELLED,
    }),
    FuturesSignalLifecycle.ACTIVE: frozenset({
        FuturesSignalLifecycle.TP1_HIT,
        FuturesSignalLifecycle.TP2_HIT,
        FuturesSignalLifecycle.SL_HIT,
        FuturesSignalLifecycle.EXPIRED,
        FuturesSignalLifecycle.INVALIDATED,
        FuturesSignalLifecycle.CANCELLED,
    }),
    FuturesSignalLifecycle.TP1_HIT: frozenset({
        FuturesSignalLifecycle.TP2_HIT,
        FuturesSignalLifecycle.SL_HIT,
        FuturesSignalLifecycle.EXPIRED,
        FuturesSignalLifecycle.CANCELLED,
    }),
    FuturesSignalLifecycle.TP2_HIT: frozenset(),
    FuturesSignalLifecycle.SL_HIT: frozenset(),
    FuturesSignalLifecycle.EXPIRED: frozenset(),
    FuturesSignalLifecycle.CANCELLED: frozenset(),
    FuturesSignalLifecycle.INVALIDATED: frozenset(),
    FuturesSignalLifecycle.REJECTED: frozenset(),
}


TERMINAL_STATES: frozenset[FuturesSignalLifecycle] = frozenset({
    FuturesSignalLifecycle.TP2_HIT,
    FuturesSignalLifecycle.SL_HIT,
    FuturesSignalLifecycle.EXPIRED,
    FuturesSignalLifecycle.CANCELLED,
    FuturesSignalLifecycle.INVALIDATED,
    FuturesSignalLifecycle.REJECTED,
})


class FuturesContractMeta(BaseModel):
    symbol: str
    provider: str = PROVIDER_ID
    contract_type: str = CONTRACT_TYPE_TARGET
    quote_asset: str = QUOTE_ASSET_TARGET
    margin_asset: str = MARGIN_ASSET_TARGET
    base_asset: str = ""
    status: str = "TRADING"
    price_precision: int = 2
    quantity_precision: int = 3
    tick_size: float | None = None
    step_size: float | None = None
    min_qty: float | None = None
    max_qty: float | None = None
    min_notional: float | None = None
    onboard_date_ms: int | None = None
    # Dynamic ranking inputs from real 24h ticker + bookTicker
    last_price: float | None = None
    bid: float | None = None
    ask: float | None = None
    spread_bps: float | None = None
    quote_volume_24h: float = 0.0
    trade_count_24h: int = 0
    price_change_pct_24h: float = 0.0
    high_24h: float | None = None
    low_24h: float | None = None
    range_volatility_pct_24h: float | None = None
    mark_price: float | None = None
    index_price: float | None = None
    funding_rate: float | None = None
    open_interest: float | None = None
    open_interest_usd: float | None = None
    data_quality_score: float = 0.0
    liquidity_score: float = 0.0
    liquidity_tier: LiquidityTier = LiquidityTier.TIER_3
    data_state: str = "DISCOVERED"
    freshness_seconds: float | None = None
    quote_timestamp_utc: str | None = None
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class FuturesCandle(BaseModel):
    symbol: str
    timeframe: str
    open_time_ms: int
    close_time_ms: int
    timestamp_utc: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    quote_volume: float
    trades: int
    taker_buy_base_volume: float
    taker_buy_quote_volume: float
    is_closed: bool
    provider: str = PROVIDER_ID


class DerivativesMetricsSnapshot(BaseModel):
    symbol: str
    provider: str = PROVIDER_ID
    contract_type: str = CONTRACT_TYPE_TARGET
    timestamp_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    # A. Open Interest
    oi_provenance: MetricProvenance = MetricProvenance.UNAVAILABLE
    open_interest_contracts: float | None = None
    open_interest_usd: float | None = None
    oi_change_1h_pct: float | None = None
    oi_change_4h_pct: float | None = None
    price_change_4h_pct: float | None = None
    price_oi_divergence: str = "UNAVAILABLE"  # NEW_LONGS | NEW_SHORTS | SHORT_COVERING | LONG_LIQUIDATION | NEUTRAL
    volume_oi_divergence: str = "UNAVAILABLE"
    oi_history_points: int = 0
    # B. Funding
    funding_provenance: MetricProvenance = MetricProvenance.UNAVAILABLE
    current_funding_rate: float | None = None
    current_funding_bps: float | None = None
    annualized_funding_pct: float | None = None
    next_funding_time_utc: str | None = None
    funding_hist_mean_bps: float | None = None
    funding_hist_std_bps: float | None = None
    funding_z_score: float | None = None
    funding_extreme: str = "NORMAL"  # EXTREME_POSITIVE | EXTREME_NEGATIVE | ELEVATED_POS | ELEVATED_NEG | NORMAL | UNAVAILABLE
    estimated_funding_cost_24h_bps_long: float | None = None
    estimated_funding_cost_24h_bps_short: float | None = None
    funding_history_points: int = 0
    # C. Order Flow
    orderflow_provenance: MetricProvenance = MetricProvenance.UNAVAILABLE
    best_bid: float | None = None
    best_ask: float | None = None
    spread_abs: float | None = None
    spread_bps: float | None = None
    bid_depth_top20: float | None = None
    ask_depth_top20: float | None = None
    bid_depth_usd_top20: float | None = None
    ask_depth_usd_top20: float | None = None
    orderbook_imbalance: float | None = None  # -1..+1
    depth_025pct_bid_usd: float | None = None
    depth_025pct_ask_usd: float | None = None
    agg_trade_buy_usd: float | None = None
    agg_trade_sell_usd: float | None = None
    agg_trade_imbalance: float | None = None  # -1..+1
    agg_trade_count: int = 0
    # D. Liquidation Intelligence
    liquidation_provenance: MetricProvenance = MetricProvenance.UNAVAILABLE
    liquidation_long_usd_recent: float | None = None
    liquidation_short_usd_recent: float | None = None
    liquidation_event_count: int = 0
    liquidation_pressure: str = "UNAVAILABLE"
    squeeze_risk: str = "UNAVAILABLE"
    liquidation_note: str = (
        "Public REST /fapi/v1/allForceOrders returns 404 and /fapi/v1/forceOrders requires API auth (401). "
        "Liquidation pressure uses live WS !forceOrder@arr events only when observed."
    )
    # E. Basis
    basis_provenance: MetricProvenance = MetricProvenance.UNAVAILABLE
    mark_price: float | None = None
    index_price: float | None = None
    estimated_settle_price: float | None = None
    basis_abs: float | None = None
    basis_bps: float | None = None
    premium_state: str = "UNAVAILABLE"  # RICH_PREMIUM | PREMIUM | FAIR | DISCOUNT | DEEP_DISCOUNT | UNAVAILABLE
    # F. Positioning
    positioning_provenance: MetricProvenance = MetricProvenance.UNAVAILABLE
    global_long_short_ratio: float | None = None
    global_long_account_pct: float | None = None
    global_short_account_pct: float | None = None
    top_account_ls_ratio: float | None = None
    top_position_ls_ratio: float | None = None
    taker_buy_sell_ratio: float | None = None
    taker_buy_vol: float | None = None
    taker_sell_vol: float | None = None
    positioning_extreme: str = "UNAVAILABLE"
    positioning_caveat: str = (
        "Binance account/top-trader ratios reflect sampled accounts, not total aggregate open interest or all market participants."
    )
    # Composite advisory summary
    derivatives_bias: str = "NEUTRAL"  # BULLISH | BEARISH | NEUTRAL | CONTRARIAN_CROWDED_LONG | CONTRARIAN_CROWDED_SHORT
    derivatives_score: float = 0.0  # -100..+100 derived directional support
    unavailable_components: list[str] = Field(default_factory=list)


class TimeframeSnapshot(BaseModel):
    timeframe: str
    closed_bars: int = 0
    latest_closed_utc: str | None = None
    trend: str = "NEUTRAL"  # BULLISH | BEARISH | NEUTRAL
    structure: str = "NEUTRAL"
    rsi14: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None
    ema9: float | None = None
    ema21: float | None = None
    ema50: float | None = None
    ema200: float | None = None
    sma20: float | None = None
    atr14: float | None = None
    natr14: float | None = None
    adx14: float | None = None
    bb_upper: float | None = None
    bb_middle: float | None = None
    bb_lower: float | None = None
    bb_width_pct: float | None = None
    vwap: float | None = None
    stoch_k: float | None = None
    stoch_d: float | None = None
    momentum10: float | None = None
    relative_volume: float | None = None
    realized_vol_ann_pct: float | None = None
    poc: float | None = None
    vah: float | None = None
    val: float | None = None
    nearest_support: float | None = None
    nearest_resistance: float | None = None
    last_close: float | None = None
    confirmed_patterns: list[str] = Field(default_factory=list)
    smc_summary: dict[str, Any] = Field(default_factory=dict)


class MTFAnalysisResult(BaseModel):
    symbol: str
    provider: str = PROVIDER_ID
    higher_tf_direction: str = "NEUTRAL"
    intermediate_tf_direction: str = "NEUTRAL"
    lower_tf_direction: str = "NEUTRAL"
    overall_alignment: str = "NEUTRAL"  # BULLISH_ALIGNED | BEARISH_ALIGNED | MIXED | NEUTRAL
    conflicting: bool = False
    aligned_count: int = 0
    evaluated_count: int = 0
    entry_trigger_ready: bool = False
    entry_trigger_note: str = ""
    independence_disclosure: str = (
        "Multi-timeframe observations derive from overlapping underlying price action on the same instrument "
        "and are NOT statistically independent confirmations."
    )
    timeframes: dict[str, TimeframeSnapshot] = Field(default_factory=dict)
    analyzed_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class FuturesRegimeResult(BaseModel):
    symbol: str
    timeframe: str = "H1"
    regime: FuturesRegime = FuturesRegime.UNCERTAIN
    adx14: float | None = None
    atr_percentile: float | None = None
    ema_slope_pct: float | None = None
    trend_efficiency: float | None = None
    vol_expansion_ratio: float | None = None
    relative_volume: float | None = None
    eligible_strategy_families: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    calculated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class SignalTransitionRecord(BaseModel):
    from_state: str | None = None
    to_state: str
    timestamp_utc: str
    reason: str


class FuturesSignalRecord(BaseModel):
    signal_id: str
    dedup_key: str
    instrument: str
    provider: str = PROVIDER_ID
    contract_type: str = CONTRACT_TYPE_TARGET
    timeframe: str = "M15"
    direction: FuturesSignalDirection
    strategy_id: str
    strategy_version: str = "1.0.0"
    generation_timestamp_utc: str
    expiry_timestamp_utc: str
    candle_timestamp_utc: str
    entry_candle_timestamp_utc: str | None = None
    entry_low: float | None = None
    entry_high: float | None = None
    entry_ref: float | None = None
    trigger_condition: str = ""
    stop_loss: float | None = None
    tp1: float | None = None
    tp2: float | None = None
    risk_reward_tp1: float | None = None
    risk_reward_tp2: float | None = None
    estimated_fee_bps: float = 10.0  # VIP0 taker 5 bps entry + 5 bps exit
    estimated_slippage_bps: float = 4.0
    estimated_funding_bps: float = 0.0
    estimated_total_cost_bps: float = 14.0
    estimated_total_cost_r: float | None = None
    expected_gross_value_r: float | None = None
    expected_net_value_r: float | None = None
    market_regime: str = FuturesRegime.UNCERTAIN.value
    mtf_confirmation: str = "NEUTRAL"
    supporting_indicators: dict[str, Any] = Field(default_factory=dict)
    supporting_patterns: list[str] = Field(default_factory=list)
    derivatives_confirmation: dict[str, Any] = Field(default_factory=dict)
    calibration_status: str = "UNAVAILABLE"  # UNAVAILABLE | BACKTEST_OOS_ONLY | PRELIMINARY_CALIBRATION | CALIBRATED
    calibrated_probability: float | None = None
    historical_strategy_win_rate_pct: float | None = None
    resolved_sample_size: int = 0
    win_rate_ci_95_low: float | None = None
    win_rate_ci_95_high: float | None = None
    probability_model_version: str | None = None
    calibration_sample_size: int = 0
    strategy_validation_status: str = "NOT_TESTED"
    invalidation_conditions: list[str] = Field(default_factory=list)
    rejection_reasons: list[str] = Field(default_factory=list)
    execution_mode: str = "SHADOW_ONLY"  # SHADOW_ONLY | DEMO_CANDIDATE (never LIVE)
    source_mode: str = "SHADOW"  # BACKTEST | SHADOW | PAPER | DEMO
    execution_eligible: bool = False
    rank_score: float = 0.0
    rank_breakdown: dict[str, float] = Field(default_factory=dict)
    lifecycle_state: FuturesSignalLifecycle = FuturesSignalLifecycle.DETECTED
    outcome: str = "UNRESOLVED"  # UNRESOLVED | WIN_TP1 | WIN_TP2 | LOSS_SL | BREAKEVEN | EXPIRED | CANCELLED | INVALIDATED
    realized_r: float | None = None
    realized_net_r: float | None = None
    exit_price: float | None = None
    partial_tp1_exit_price: float | None = None
    resolution_source: str | None = None  # BINANCE_FUTURES_CLOSED_CANDLE | SIGNAL_TTL_EXPIRY
    resolution_candle_timestamp_utc: str | None = None
    market_data_reference: str | None = None
    hit_tp1: bool = False
    hit_tp2: bool = False
    closed_at_utc: str | None = None
    holding_minutes: float | None = None
    explanation: str = ""
    transitions: list[SignalTransitionRecord] = Field(default_factory=list)

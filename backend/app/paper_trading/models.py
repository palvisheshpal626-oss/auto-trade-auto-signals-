"""Pydantic v2 contracts for M17 Paper Trading Engine & Virtual Broker."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class PaperEngineStatus(StrEnum):
    STOPPED = "STOPPED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"


class PaperTradingMode(StrEnum):
    MANUAL = "MANUAL"
    AUTOMATED = "AUTOMATED"
    STRATEGY_SPECIFIC = "STRATEGY_SPECIFIC"
    MULTI_STRATEGY = "MULTI_STRATEGY"
    MULTI_SYMBOL = "MULTI_SYMBOL"
    HISTORICAL_REPLAY = "HISTORICAL_REPLAY"


class SlippageModel(StrEnum):
    FIXED = "FIXED"
    SPREAD_SENSITIVE = "SPREAD_SENSITIVE"
    VOLATILITY_SENSITIVE = "VOLATILITY_SENSITIVE"


class VirtualOrderType(StrEnum):
    MARKET_BUY = "MARKET_BUY"
    MARKET_SELL = "MARKET_SELL"
    BUY_LIMIT = "BUY_LIMIT"
    SELL_LIMIT = "SELL_LIMIT"
    BUY_STOP = "BUY_STOP"
    SELL_STOP = "SELL_STOP"


class VirtualOrderStatus(StrEnum):
    PENDING = "PENDING"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class VirtualPositionStatus(StrEnum):
    OPEN = "OPEN"
    PARTIALLY_CLOSED = "PARTIALLY_CLOSED"
    CLOSED = "CLOSED"


class VirtualAccountSettings(BaseModel):
    initial_balance: float = Field(default=10_000.0, gt=0.0)
    currency: str = "USD"
    leverage: int = Field(default=100, ge=1, le=1000)
    max_lot_size: float = Field(default=10.0, gt=0.0, le=100.0)
    min_lot_size: float = Field(default=0.01, gt=0.0)
    lot_step: float = Field(default=0.01, gt=0.0)
    default_risk_pct: float = Field(default=1.0, gt=0.0, le=10.0)
    commission_per_lot: float = Field(default=7.0, ge=0.0)
    spread_points_fallback: float = Field(default=12.0, ge=0.0)
    slippage_model: SlippageModel = SlippageModel.FIXED
    slippage_points: float = Field(default=2.0, ge=0.0)
    swap_long_points: float = 0.0
    swap_short_points: float = 0.0
    execution_delay_ms: int = Field(default=0, ge=0, le=5000)
    max_exposure_pct: float = Field(default=50.0, gt=0.0, le=100.0)
    max_quote_age_seconds: float = Field(default=5.0, gt=0.0)


class VirtualAccount(BaseModel):
    account_id: str = "virtual_default"
    label: str = "VIRTUAL_PAPER_ACCOUNT"
    currency: str = "USD"
    initial_balance: float = 10_000.0
    balance: float = 10_000.0
    equity: float = 10_000.0
    used_margin: float = 0.0
    free_margin: float = 10_000.0
    floating_pnl: float = 0.0
    realized_pnl: float = 0.0
    total_profit: float = 0.0
    total_loss: float = 0.0
    peak_equity: float = 10_000.0
    current_drawdown_pct: float = 0.0
    max_drawdown_pct: float = 0.0
    available_buying_power: float = 1_000_000.0
    exposure_pct: float = 0.0
    settings: VirtualAccountSettings = Field(default_factory=VirtualAccountSettings)
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class VirtualQuote(BaseModel):
    symbol: str
    bid: float
    ask: float
    timestamp_utc: str
    source: str = "MT5_LIVE"  # MT5_LIVE | HISTORICAL_REPLAY | TEST_QUOTE
    is_stale: bool = False


class VirtualOrderRequest(BaseModel):
    symbol: str = "EURUSD"
    asset_class: str = "FOREX"
    timeframe: str = "H1"
    order_type: VirtualOrderType = VirtualOrderType.MARKET_BUY
    direction: str = "BUY"  # BUY | SELL
    volume: float | None = Field(default=0.10, gt=0.0, le=100.0)
    requested_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    trailing_stop_pips: float = Field(default=0.0, ge=0.0)
    break_even_trigger_pips: float = Field(default=0.0, ge=0.0)
    strategy_id: str = "MANUAL"
    strategy_version: str = "1.0.0"
    signal_id: str | None = None
    idempotency_key: str | None = None
    mode: PaperTradingMode = PaperTradingMode.MANUAL
    entry_reason: str = "Manual virtual order"
    quote_override: VirtualQuote | None = None


class VirtualOrder(BaseModel):
    order_id: str
    idempotency_key: str
    strategy_id: str
    strategy_version: str
    signal_id: str | None = None
    symbol: str
    asset_class: str
    timeframe: str
    order_type: VirtualOrderType
    direction: str
    requested_entry_price: float | None = None
    simulated_fill_price: float | None = None
    volume: float
    stop_loss: float | None = None
    take_profit: float | None = None
    trailing_stop_pips: float = 0.0
    break_even_trigger_pips: float = 0.0
    spread_cost: float = 0.0
    slippage_cost: float = 0.0
    commission_cost: float = 0.0
    swap_cost: float = 0.0
    status: VirtualOrderStatus
    execution_reason: str = ""
    related_position_id: str | None = None
    mode: PaperTradingMode = PaperTradingMode.MANUAL
    quote_source: str = "UNKNOWN"
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    filled_at_utc: str | None = None


class VirtualPosition(BaseModel):
    position_id: str
    order_id: str
    strategy_id: str
    strategy_version: str
    symbol: str
    asset_class: str
    timeframe: str = "H1"
    direction: str
    entry_price: float
    current_price: float
    volume: float
    initial_volume: float
    stop_loss: float | None = None
    take_profit: float | None = None
    trailing_stop_pips: float = 0.0
    break_even_trigger_pips: float = 0.0
    break_even_moved: bool = False
    partial_close_history: list[dict[str, Any]] = Field(default_factory=list)
    floating_pnl: float = 0.0
    realized_pnl: float = 0.0
    commission_cost: float = 0.0
    slippage_cost: float = 0.0
    swap_cost: float = 0.0
    spread_cost: float = 0.0
    status: VirtualPositionStatus = VirtualPositionStatus.OPEN
    mode: PaperTradingMode = PaperTradingMode.MANUAL
    entry_reason: str = ""
    opened_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class VirtualTrade(BaseModel):
    trade_id: str
    position_id: str
    order_id: str
    strategy_id: str
    strategy_version: str
    symbol: str
    asset_class: str
    timeframe: str
    direction: str
    entry_price: float
    exit_price: float
    volume: float
    gross_pnl: float
    commission_cost: float
    slippage_cost: float
    swap_cost: float
    spread_cost: float
    net_pnl: float
    holding_seconds: float
    entry_reason: str = ""
    exit_reason: str = ""
    mode: PaperTradingMode = PaperTradingMode.MANUAL
    opened_at_utc: str
    closed_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class PositionModifyRequest(BaseModel):
    stop_loss: float | None = None
    take_profit: float | None = None
    trailing_stop_pips: float | None = Field(default=None, ge=0.0)
    break_even_trigger_pips: float | None = Field(default=None, ge=0.0)


class PartialCloseRequest(BaseModel):
    close_fraction: float = Field(default=0.5, gt=0.0, lt=1.0)


class PaperStrategyConfig(BaseModel):
    strategy_id: str
    enabled: bool = False
    symbols: list[str] = Field(default_factory=lambda: ["EURUSD"])
    timeframes: list[str] = Field(default_factory=lambda: ["H1"])
    version: str = "1.0.0"
    max_concurrent_positions: int = Field(default=2, ge=1, le=20)


class PaperEquityPoint(BaseModel):
    timestamp_utc: str
    balance: float
    equity: float
    drawdown_pct: float
    floating_pnl: float
    mode: str = "PAPER"


class PaperLogEntry(BaseModel):
    log_id: str
    event_type: str
    message: str
    symbol: str | None = None
    order_id: str | None = None
    position_id: str | None = None
    strategy_id: str | None = None
    timestamp_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class PaperAnalytics(BaseModel):
    initial_balance: float = 10_000.0
    current_balance: float = 10_000.0
    current_equity: float = 10_000.0
    net_profit: float = 0.0
    gross_profit: float = 0.0
    gross_loss: float = 0.0
    floating_pnl: float = 0.0
    realized_pnl: float = 0.0
    win_rate: float = 0.0
    loss_rate: float = 0.0
    profit_factor: float = 0.0
    expectancy: float = 0.0
    average_win: float = 0.0
    average_loss: float = 0.0
    average_rr: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    recovery_factor: float = 0.0
    max_drawdown_pct: float = 0.0
    current_drawdown_pct: float = 0.0
    max_consecutive_wins: int = 0
    max_consecutive_losses: int = 0
    total_trades: int = 0
    open_positions_count: int = 0
    closed_positions_count: int = 0
    average_duration_seconds: float = 0.0
    commission_paid: float = 0.0
    swap_paid: float = 0.0
    slippage_cost: float = 0.0
    sample_warning: str | None = None


class LeaderboardRow(BaseModel):
    strategy_id: str
    strategy_name: str
    category: str
    source: str  # BACKTEST | OOS | PAPER | COMBINED
    total_trades: int = 0
    net_profit: float = 0.0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    expectancy: float = 0.0
    max_drawdown_pct: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    recovery_factor: float = 0.0
    average_rr: float = 0.0
    avg_duration_seconds: float = 0.0
    consecutive_wins: int = 0
    consecutive_losses: int = 0
    oos_stability: float = 0.0
    validation_status: str = "UNTESTED"
    observation_period: str = ""
    sample_sufficient: bool = False

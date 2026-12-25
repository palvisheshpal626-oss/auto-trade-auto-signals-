"""Typed Pydantic v2 models for multi-venue Exchange Execution (Spot & Futures isolated)."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ExchangeVenue(StrEnum):
    BINANCE_SPOT = "BINANCE_SPOT"
    BINANCE_FUTURES = "BINANCE_FUTURES"


class ExchangeEnvironment(StrEnum):
    DISABLED = "DISABLED"
    DEMO = "DEMO"
    TESTNET = "TESTNET"
    LIVE = "LIVE"


class ExecutionCapability(StrEnum):
    DATA_ONLY = "DATA_ONLY"
    DEMO_EXECUTABLE = "DEMO_EXECUTABLE"
    LIVE_EXECUTABLE = "LIVE_EXECUTABLE"
    DISABLED = "DISABLED"
    UNSUPPORTED = "UNSUPPORTED"


class ExchangeSymbolRules(BaseModel):
    venue: ExchangeVenue
    symbol: str
    status: str = "UNKNOWN"
    base_asset: str = ""
    quote_asset: str = ""
    margin_asset: str | None = None
    contract_type: str = "SPOT"
    tick_size: float = 0.0
    step_size: float = 0.0
    min_qty: float = 0.0
    max_qty: float = 0.0
    min_notional: float = 0.0
    market_min_qty: float | None = None
    market_step_size: float | None = None
    base_precision: int = 8
    quote_precision: int = 8
    order_types: list[str] = Field(default_factory=list)
    fetched_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class ExchangeBalance(BaseModel):
    asset: str
    free: float = 0.0
    locked: float = 0.0
    total: float = 0.0
    # Futures-only fields (left None on Spot)
    wallet_balance: float | None = None
    unrealized_pnl: float | None = None
    margin_balance: float | None = None
    available_balance: float | None = None


class ExchangePermissionStatus(BaseModel):
    configured: bool = False
    connected: bool = False
    verified: bool = False
    can_read: bool = False
    can_trade: bool = False
    spot_enabled: bool = False
    futures_enabled: bool = False
    withdrawals_enabled: bool | None = None  # True blocks activation!
    account_type: str = "UNKNOWN"
    permissions: list[str] = Field(default_factory=list)
    verification_error: str | None = None
    verified_at_utc: str | None = None


class ExchangeVenueStatus(BaseModel):
    venue: ExchangeVenue
    provider_id: str
    environment: ExchangeEnvironment = ExchangeEnvironment.DISABLED
    capability: ExecutionCapability = ExecutionCapability.DATA_ONLY
    credential_source: str = "NONE"  # ENV | DPAPI_VAULT | FERNET_VAULT | NONE
    api_key_masked: str = ""
    base_url: str = ""
    real_trading_authorized: bool = False
    permissions: ExchangePermissionStatus = Field(default_factory=ExchangePermissionStatus)
    order_validation_passed: bool = False
    supported_trading_symbols_count: int = 0
    last_sync_utc: str | None = None
    last_error: str | None = None


class ExchangeAccountSummary(BaseModel):
    venue: ExchangeVenue
    environment: ExchangeEnvironment
    configured: bool = False
    connected: bool = False
    account_label: str = ""
    currency: str = "USDT"
    total_balance: float | None = None
    available_balance: float | None = None
    # Futures-only margin/PnL/mode fields (None on Spot)
    margin_balance: float | None = None
    used_margin: float | None = None
    unrealized_pnl: float | None = None
    position_mode: str | None = None  # ONE_WAY | HEDGE
    realized_pnl_total: float | None = None
    fees_total: float | None = None
    funding_fees_total: float | None = None
    balances: list[ExchangeBalance] = Field(default_factory=list)
    open_positions_count: int = 0
    open_orders_count: int = 0
    trades_count: int = 0
    synced_at_utc: str | None = None
    error: str | None = None


class ExchangeOrderRequest(BaseModel):
    venue: ExchangeVenue
    symbol: str
    side: str  # BUY | SELL
    order_type: str = "MARKET"  # MARKET | LIMIT | STOP_MARKET | TAKE_PROFIT_MARKET
    quantity: float = Field(gt=0.0)
    price: float | None = Field(default=None, gt=0.0)
    stop_price: float | None = Field(default=None, gt=0.0)
    stop_loss: float | None = Field(default=None, gt=0.0)
    take_profit: float | None = Field(default=None, gt=0.0)
    time_in_force: str = "GTC"
    reduce_only: bool = False
    close_position: bool = False
    client_order_id: str | None = None
    strategy_id: str = "MANUAL_EXCHANGE"
    timeframe: str = "M15"
    test_only: bool = True  # Safe default: validate via /order/test, zero fill!
    confirm: bool = False
    allow_live: bool = False


class ExchangeOrderRecord(BaseModel):
    internal_order_id: str
    venue: ExchangeVenue
    environment: ExchangeEnvironment
    approval_id: str | None = None
    exchange_order_id: str | None = None
    client_order_id: str = ""
    symbol: str
    side: str
    order_type: str
    quantity: float
    executed_qty: float = 0.0
    price: float | None = None
    avg_fill_price: float | None = None
    stop_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    reduce_only: bool = False
    status: str = "PENDING"
    commission: float = 0.0
    commission_asset: str = ""
    test_only: bool = True
    error_message: str | None = None
    strategy_id: str = ""
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class ExchangePositionRecord(BaseModel):
    venue: ExchangeVenue
    environment: ExchangeEnvironment
    symbol: str
    position_side: str = "BOTH"  # BOTH | LONG | SHORT
    direction: str = "FLAT"  # BUY | SELL | FLAT
    quantity: float = 0.0
    entry_price: float = 0.0
    mark_price: float = 0.0
    liquidation_price: float | None = None
    leverage: int = 1
    margin_type: str = "cross"
    isolated_margin: float = 0.0
    unrealized_pnl: float = 0.0
    stop_loss: float | None = None
    take_profit: float | None = None
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class ExchangeTradeRecord(BaseModel):
    venue: ExchangeVenue
    environment: ExchangeEnvironment
    trade_id: str
    order_id: str
    symbol: str
    side: str
    price: float
    quantity: float
    quote_qty: float = 0.0
    commission: float = 0.0
    commission_asset: str = ""
    realized_pnl: float = 0.0
    is_maker: bool = False
    executed_at_utc: str


class ExchangeReconciliationResult(BaseModel):
    venue: ExchangeVenue
    environment: ExchangeEnvironment
    reconciled_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    exchange_open_orders: int = 0
    local_open_orders: int = 0
    exchange_open_positions: int = 0
    local_open_positions: int = 0
    discrepancies: list[dict[str, Any]] = Field(default_factory=list)
    status: str = "OK"  # OK | DISCREPANCY | UNAVAILABLE
    error: str | None = None

"""Typed Pydantic v2 Contracts for M19 MT5 Execution & Position Management."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ExecutionMode(StrEnum):
    PAPER = "PAPER"
    MT5_DEMO = "MT5_DEMO"
    MT5_LIVE = "MT5_LIVE"


class AccountTradeMode(StrEnum):
    DEMO = "DEMO"
    REAL = "REAL"
    CONTEST = "CONTEST"
    UNKNOWN = "UNKNOWN"


class ErrorClassification(StrEnum):
    RETRYABLE = "RETRYABLE"
    NON_RETRYABLE = "NON_RETRYABLE"
    REQUIRES_REAPPROVAL = "REQUIRES_REAPPROVAL"
    REQUIRES_MANUAL_REVIEW = "REQUIRES_MANUAL_REVIEW"
    CRITICAL_UNPROTECTED_POSITION = "CRITICAL_UNPROTECTED_POSITION"


class ExecutionOrderStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    FILLED = "FILLED"
    PARTIAL_FILL = "PARTIAL_FILL"
    PENDING = "PENDING"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    CRITICAL_UNPROTECTED = "CRITICAL_UNPROTECTED"


class MT5ExecutionOrder(BaseModel):
    internal_order_id: str
    approval_id: str
    trade_intent_id: str
    idempotency_key: str
    execution_mode: ExecutionMode = ExecutionMode.MT5_DEMO
    broker_order_ticket: int | None = None
    broker_deal_ticket: int | None = None
    position_ticket: int | None = None
    symbol: str
    direction: str
    order_type: str
    requested_volume: float
    executed_volume: float = 0.0
    remaining_volume: float = 0.0
    requested_price: float | None = None
    actual_fill_price: float | None = None
    requested_sl: float
    actual_sl: float | None = None
    requested_tp: float | None = None
    actual_tp: float | None = None
    spread_at_submission: float = 0.0
    slippage_signed: float = 0.0
    slippage_abs: float = 0.0
    commission: float = 0.0
    swap: float = 0.0
    retcode: int | None = None
    broker_comment: str = ""
    status: ExecutionOrderStatus = ExecutionOrderStatus.SUBMITTED
    sl_tp_verified: bool = False
    error_classification: ErrorClassification | None = None
    strategy_id: str = ""
    phase_id: str | None = None
    active_risk_mode: str = "PERCENTAGE_RISK"
    decision_provenance: dict[str, Any] | None = None
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class MT5ActivePosition(BaseModel):
    internal_trade_id: str
    internal_order_id: str
    position_ticket: int
    symbol: str
    direction: str
    volume: float
    initial_volume: float
    entry_price: float
    current_price: float
    sl: float | None = None
    tp: float | None = None
    approved_sl_floor: float | None = None
    floating_pnl: float = 0.0
    commission: float = 0.0
    swap: float = 0.0
    estimated_net_pnl: float = 0.0
    active_risk_mode: str = "PERCENTAGE_RISK"
    configured_tp_money: float | None = None
    configured_sl_money: float | None = None
    remaining_to_tp_money: float | None = None
    remaining_to_sl_money: float | None = None
    decision_provenance: dict[str, Any] | None = None
    strategy_id: str = ""
    phase_id: str | None = None
    execution_mode: ExecutionMode = ExecutionMode.MT5_DEMO
    break_even_applied: bool = False
    trailing_enabled: bool = False
    trailing_distance_pips: float = 20.0
    sl_tp_verified: bool = False
    is_critical_unprotected: bool = False
    status: str = "OPEN"  # OPEN | CLOSED | CRITICAL_UNPROTECTED
    opened_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    last_reconciled_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class MT5TradeRecord(BaseModel):
    trade_id: str
    internal_order_id: str
    position_ticket: int
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    executed_volume: float
    realized_pnl: float
    commission: float = 0.0
    swap: float = 0.0
    strategy_id: str = ""
    phase_id: str | None = None
    execution_mode: ExecutionMode = ExecutionMode.MT5_DEMO
    exit_reason: str = "CLOSED"
    opened_at_utc: str
    closed_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class ExecutionLifecycleEvent(BaseModel):
    event_id: str
    event_type: str
    internal_order_id: str | None = None
    position_ticket: int | None = None
    symbol: str | None = None
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    timestamp_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class ReconciliationDiscrepancy(BaseModel):
    discrepancy_id: str
    discrepancy_type: str
    symbol: str
    ticket: int | None = None
    details: str
    resolved: bool = False
    detected_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class PositionManagementSettings(BaseModel):
    execution_mode: ExecutionMode = ExecutionMode.MT5_DEMO
    allow_live_execution: bool = False
    break_even_enabled: bool = True
    break_even_activation_pips: float = Field(default=15.0, ge=1.0)
    break_even_offset_pips: float = Field(default=2.0, ge=0.0)
    trailing_enabled: bool = True
    trailing_distance_pips: float = Field(default=20.0, ge=1.0)
    trailing_step_pips: float = Field(default=5.0, ge=0.5)
    partial_close_enabled: bool = True
    partial_close_pct: float = Field(default=0.5, gt=0.0, lt=1.0)
    reconciliation_interval_seconds: float = Field(default=5.0, ge=1.0, le=60.0)
    max_retries: int = Field(default=3, ge=1, le=5)
    sl_tp_attach_retries: int = Field(default=3, ge=1, le=5)


class ExecuteApprovedPayload(BaseModel):
    approval_id: str
    order_type: str = "MARKET"  # MARKET | LIMIT | STOP
    requested_price: float | None = None


class ModifySLTPPayload(BaseModel):
    sl: float | None = None
    tp: float | None = None
    confirm: bool = True


class TrailingConfigPayload(BaseModel):
    enabled: bool = True
    distance_pips: float = Field(default=20.0, ge=1.0)


class PartialClosePayload(BaseModel):
    fraction: float = Field(default=0.5, gt=0.0, lt=1.0)
    volume: float | None = Field(default=None, gt=0.0)
    confirm: bool = False


class ClosePositionPayload(BaseModel):
    confirm: bool = False


class ApplyMoneySLTPPayload(BaseModel):
    confirm: bool = False
    position_ticket: int | None = None

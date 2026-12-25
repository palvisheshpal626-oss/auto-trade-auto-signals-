"""Typed Pydantic v2 Contracts for M18 Independent Risk Management Engine."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class RuleStatus(StrEnum):
    PASS = "PASS"
    WARNING = "WARNING"
    BLOCKED = "BLOCKED"
    DISABLED = "DISABLED"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"


class KillSwitchState(BaseModel):
    global_emergency_stop: bool = False
    global_trading_enabled: bool = True
    forex_enabled: bool = True
    crypto_enabled: bool = True
    paper_trading_enabled: bool = True
    disabled_strategies: list[str] = Field(default_factory=list)
    disabled_symbols: list[str] = Field(default_factory=list)
    activated_by: str | None = None
    activated_at_utc: str | None = None
    reason: str | None = None
    auto_triggered: bool = False


class RiskSettings(BaseModel):
    version: int = 1
    max_risk_per_trade_pct: float = Field(default=1.0, gt=0.0, le=10.0)
    fixed_monetary_risk: float | None = Field(default=None, gt=0.0)
    max_daily_loss_pct: float = Field(default=3.0, gt=0.0, le=50.0)
    max_weekly_loss_pct: float = Field(default=7.0, gt=0.0, le=50.0)
    max_total_drawdown_pct: float = Field(default=15.0, gt=0.0, le=80.0)
    max_open_positions: int = Field(default=10, ge=1, le=100)
    max_simultaneous_per_symbol: int = Field(default=2, ge=1, le=20)
    max_daily_trades: int = Field(default=30, ge=1, le=500)
    max_consecutive_losses: int = Field(default=5, ge=1, le=50)
    max_total_exposure_pct: float = Field(default=50.0, gt=0.0, le=100.0)
    max_currency_exposure_pct: float = Field(default=35.0, gt=0.0, le=100.0)
    max_crypto_exposure_pct: float = Field(default=25.0, gt=0.0, le=100.0)
    max_margin_utilization_pct: float = Field(default=60.0, gt=0.0, le=100.0)
    max_spread_points_forex: float = Field(default=35.0, gt=0.0)
    max_spread_points_crypto: float = Field(default=250.0, gt=0.0)
    max_slippage_points: float = Field(default=20.0, gt=0.0)
    max_quote_age_seconds: float = Field(default=5.0, gt=0.0)
    min_stop_pips: float = Field(default=5.0, ge=0.0)
    min_risk_reward: float = Field(default=1.2, gt=0.0)
    min_data_quality: float = Field(default=0.5, ge=0.0, le=1.0)
    news_blackout_enabled: bool = True
    news_pre_minutes: int = Field(default=30, ge=0, le=240)
    news_post_minutes: int = Field(default=15, ge=0, le=240)
    approval_ttl_seconds: int = Field(default=60, ge=5, le=600)
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class RiskRuleEvaluation(BaseModel):
    rule_id: str
    rule_name: str
    purpose: str
    status: RuleStatus
    current_value: str = ""
    threshold: str = ""
    audit_code: str
    message: str
    evaluated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class PositionSizingResult(BaseModel):
    symbol: str
    account_currency: str = "USD"
    equity: float
    risk_pct: float
    risk_amount: float
    entry_price: float
    stop_loss: float
    stop_distance_pips: float
    tick_size: float
    tick_value: float
    contract_size: float
    conversion_rate: float
    calculated_lots: float
    estimated_loss_at_sl: float
    estimated_margin: float
    notes: list[str] = Field(default_factory=list)


class ApprovedOrder(BaseModel):
    approval_id: str
    trade_intent_id: str
    account_context: str  # PAPER | LIVE
    account_id: str
    symbol: str
    asset_class: str
    direction: str
    order_type: str
    approved_volume: float
    entry_price: float
    stop_loss: float
    take_profit: float | None = None
    max_permitted_risk: float
    risk_calculation: PositionSizingResult
    strategy_id: str
    strategy_version: str
    idempotency_key: str
    approval_status: str = "APPROVED"
    approved_at_utc: str
    expires_at_utc: str
    signature_token: str
    active_risk_mode: str = "PERCENTAGE_RISK"
    money_management: dict[str, Any] | None = None
    decision_provenance: dict[str, Any] | None = None


class RiskRejection(BaseModel):
    rejection_id: str
    trade_intent_id: str
    account_context: str
    symbol: str
    strategy_id: str
    direction: str
    blocking_rule_id: str
    audit_code: str
    reason: str
    rule_evaluations: list[RiskRuleEvaluation] = Field(default_factory=list)
    rejected_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class RiskValidationResponse(BaseModel):
    approved: bool
    approved_order: ApprovedOrder | None = None
    rejection: RiskRejection | None = None
    rule_evaluations: list[RiskRuleEvaluation] = Field(default_factory=list)
    latency_ms: float = 0.0


class ExposureSummary(BaseModel):
    account_context: str
    total_exposure_pct: float = 0.0
    forex_exposure_pct: float = 0.0
    crypto_exposure_pct: float = 0.0
    currency_net_exposure: dict[str, float] = Field(default_factory=dict)
    currency_gross_exposure: dict[str, float] = Field(default_factory=dict)
    crypto_asset_exposure: dict[str, float] = Field(default_factory=dict)
    correlation_status: str = "UNAVAILABLE_INSUFFICIENT_HISTORY"
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class DrawdownState(BaseModel):
    account_context: str = "PAPER"
    current_equity: float = 10_000.0
    current_balance: float = 10_000.0
    daily_starting_equity: float = 10_000.0
    weekly_starting_equity: float = 10_000.0
    peak_equity: float = 10_000.0
    daily_drawdown_pct: float = 0.0
    weekly_drawdown_pct: float = 0.0
    total_drawdown_pct: float = 0.0
    consecutive_losses: int = 0
    daily_trades_count: int = 0
    daily_date_utc: str = Field(default_factory=lambda: datetime.now(UTC).date().isoformat())
    weekly_key_utc: str = Field(
        default_factory=lambda: (
            f"{datetime.now(UTC).isocalendar().year}-W{datetime.now(UTC).isocalendar().week:02d}"
        )
    )
    auto_locked: bool = False
    lock_reason: str | None = None


class RiskAccountSnapshot(BaseModel):
    account_context: str = "PAPER"
    account_id: str = "virtual_default"
    currency: str = "USD"
    balance: float
    equity: float
    free_margin: float
    used_margin: float
    leverage: int = 100
    open_positions: list[dict[str, Any]] = Field(default_factory=list)
    consecutive_losses: int = 0
    daily_trades_count: int = 0


class RiskValidationRequest(BaseModel):
    trade_intent_id: str
    symbol: str = "EURUSD"
    asset_class: str = "FOREX"
    timeframe: str = "H1"
    direction: str = "BUY"
    entry_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    strategy_id: str = "TF_01"
    strategy_version: str = "1.0.0"
    validation_status: str = "VALID"
    data_quality: float = 1.0
    signal_timestamp_utc: str | None = None
    expiration_timestamp_utc: str | None = None
    account_context: str = "PAPER"
    bid: float | None = None
    ask: float | None = None
    quote_timestamp_utc: str | None = None
    expected_slippage_points: float = 2.0
    conversion_rate: float = 1.0
    suggested_volume: float | None = Field(default=None, gt=0.0)
    max_risk_pct_override: float | None = Field(default=None, gt=0.0, le=2.5)
    account_override: RiskAccountSnapshot | None = None
    decision_provenance: dict[str, Any] | None = None
    provider: str = "mt5_broker_terminal"
    symbol_spec_override: dict[str, Any] | None = None


class RiskMode(StrEnum):
    FIXED_MONEY_SL_TP = "FIXED_MONEY_SL_TP"
    PERCENTAGE_RISK = "PERCENTAGE_RISK"
    ATR_BASED = "ATR_BASED"
    STRATEGY_DEFINED = "STRATEGY_DEFINED"
    MANUAL = "MANUAL"


class MoneyManagementSettings(BaseModel):
    active_risk_mode: RiskMode = RiskMode.PERCENTAGE_RISK
    enable_money_tp: bool = False
    enable_money_sl: bool = False
    take_profit_amount: float = Field(default=100.0, gt=0.0)
    stop_loss_amount: float = Field(default=200.0, gt=0.0)
    account_currency: str = "USD"
    apply_to_all_strategies: bool = True
    selected_strategies: list[str] = Field(default_factory=list)
    apply_to_all_symbols: bool = True
    selected_symbols: list[str] = Field(default_factory=list)
    apply_to_new_trades: bool = True
    apply_to_existing_positions: bool = False
    reject_on_broker_mismatch: bool = True
    estimated_commission_per_lot: float = Field(default=0.0, ge=0.0)
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class MoneySLTPPreviewRequest(BaseModel):
    symbol: str = "EURUSD"
    direction: str = "BUY"
    volume: float = Field(default=0.10, gt=0.0)
    entry_price: float | None = None
    take_profit_amount: float | None = Field(default=None, gt=0.0)
    stop_loss_amount: float | None = Field(default=None, gt=0.0)
    estimated_commission_per_lot: float | None = Field(default=None, ge=0.0)


class MoneySLTPQuote(BaseModel):
    symbol: str
    direction: str
    volume: float
    entry_price: float
    account_currency: str = "USD"
    requested_tp_amount: float | None = None
    requested_sl_amount: float | None = None
    calculated_tp_price: float | None = None
    calculated_sl_price: float | None = None
    estimated_gross_tp_money: float | None = None
    estimated_gross_sl_money: float | None = None
    estimated_commission: float = 0.0
    estimated_swap: float = 0.0
    estimated_net_tp_money: float | None = None
    estimated_net_sl_money: float | None = None
    tp_diff_amount: float | None = None
    sl_diff_amount: float | None = None
    calculation_method: str = "SPEC_TICK_VALUE_FORMULA"
    broker_stops_level_points: float = 0.0
    broker_freeze_level_points: float = 0.0
    broker_tick_size: float = 0.00001
    broker_tick_value: float = 1.0
    broker_contract_size: float = 100_000.0
    broker_valid: bool = True
    validation_errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    disclaimer: str = (
        "Calculated targets are estimates; market gaps, slippage, spreads, commission, "
        "and swap can cause actual realized P&L to differ."
    )


class KillSwitchActionRequest(BaseModel):
    scope: str = "GLOBAL"  # GLOBAL | FOREX | CRYPTO | PAPER | STRATEGY | SYMBOL
    target: str | None = None
    reason: str = "Manual operator action"
    activated_by: str = "OPERATOR"
    confirm: bool = False

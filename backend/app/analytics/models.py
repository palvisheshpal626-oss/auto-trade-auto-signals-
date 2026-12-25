"""Pydantic v2 contracts for M20 Portfolio Analytics Engine."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field


class AccountPerformanceSummary(BaseModel):
    execution_mode: str
    currency: str = "USD"
    initial_balance: float = 0.0
    balance: float = 0.0
    equity: float = 0.0
    used_margin: float = 0.0
    free_margin: float = 0.0
    floating_pnl: float = 0.0
    realized_pnl: float = 0.0
    total_pnl: float = 0.0
    daily_pnl: float = 0.0
    weekly_pnl: float = 0.0
    monthly_pnl: float = 0.0
    total_return_pct: float = 0.0


class DrawdownAnalytics(BaseModel):
    current_drawdown_pct: float = 0.0
    max_drawdown_pct: float = 0.0
    peak_equity: float = 0.0
    ulcer_index: float = 0.0
    consecutive_wins: int = 0
    consecutive_losses: int = 0


class TradePerformanceSummary(BaseModel):
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    breakeven_trades: int = 0
    win_rate: float = 0.0
    loss_rate: float = 0.0
    average_win: float = 0.0
    average_loss: float = 0.0
    largest_win: float = 0.0
    largest_loss: float = 0.0
    profit_factor: float = 0.0
    expectancy: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0
    recovery_factor: float = 0.0
    average_holding_seconds: float = 0.0
    sample_warning: str | None = None


class StrategyAttributionRow(BaseModel):
    strategy_id: str
    total_trades: int = 0
    win_rate: float = 0.0
    net_pnl: float = 0.0
    average_profit: float = 0.0
    average_loss: float = 0.0
    profit_factor: float = 0.0
    expectancy: float = 0.0
    sample_sufficient: bool = False
    status_label: str = "INSUFFICIENT_SAMPLE"


class SymbolAttributionRow(BaseModel):
    symbol: str
    asset_class: str = "FOREX"
    total_trades: int = 0
    win_rate: float = 0.0
    net_pnl: float = 0.0
    long_pnl: float = 0.0
    short_pnl: float = 0.0


class PortfolioCharts(BaseModel):
    equity_curve: list[dict[str, float | str]] = Field(default_factory=list)
    daily_pnl: list[dict[str, float | str]] = Field(default_factory=list)
    monthly_pnl: list[dict[str, float | str]] = Field(default_factory=list)
    long_vs_short: dict[str, float] = Field(default_factory=dict)


class PortfolioReport(BaseModel):
    execution_mode: str
    account: AccountPerformanceSummary
    drawdown: DrawdownAnalytics
    trades: TradePerformanceSummary
    strategy_attribution: list[StrategyAttributionRow] = Field(default_factory=list)
    symbol_attribution: list[SymbolAttributionRow] = Field(default_factory=list)
    charts: PortfolioCharts = Field(default_factory=PortfolioCharts)
    generated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())

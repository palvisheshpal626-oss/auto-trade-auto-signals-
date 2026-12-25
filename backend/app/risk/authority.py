"""Authoritative Risk & Daily Profit/Loss Configuration, Ledger, and Persistent Lock Engine."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from loguru import logger
from pydantic import BaseModel, Field


class ProfitTargetMode(StrEnum):
    PERCENTAGE = "PERCENTAGE"
    CURRENCY = "CURRENCY"


class ProfitTriggerMethod(StrEnum):
    TOTAL_EQUITY_PROFIT_INCLUDING_FLOATING = "TOTAL_EQUITY_PROFIT_INCLUDING_FLOATING"
    REALIZED_NET_PROFIT_ONLY = "REALIZED_NET_PROFIT_ONLY"


class ProfitTargetBehavior(StrEnum):
    STOP_NEW_ENTRIES_MANAGE_OPEN = "STOP_NEW_ENTRIES_MANAGE_OPEN"
    STOP_AND_REQUEST_CLOSE_ALL = "STOP_AND_REQUEST_CLOSE_ALL"


class DailyLossBehavior(StrEnum):
    STOP_NEW_ENTRIES_MANAGE_OPEN = "STOP_NEW_ENTRIES_MANAGE_OPEN"
    STOP_AND_EMERGENCY_CLOSE = "STOP_AND_EMERGENCY_CLOSE"


class DailyLockState(StrEnum):
    UNLOCKED = "UNLOCKED"
    DAILY_PROFIT_TARGET_REACHED = "DAILY_PROFIT_TARGET_REACHED"
    DAILY_LOSS_LIMIT_REACHED = "DAILY_LOSS_LIMIT_REACHED"
    MAX_DRAWDOWN_LOCKED = "MAX_DRAWDOWN_LOCKED"
    CONSECUTIVE_LOSSES_PAUSED = "CONSECUTIVE_LOSSES_PAUSED"
    MAX_DAILY_TRADES_REACHED = "MAX_DAILY_TRADES_REACHED"
    CONFIG_VERSION_MISMATCH = "CONFIG_VERSION_MISMATCH"


class AuthoritativeRiskConfig(BaseModel):
    """Single source of truth shared by M18, FundManager, GlobalOpportunityEngine, and M19."""

    config_version: int = Field(default=1, ge=1)
    # Per-trade & portfolio risk
    max_risk_per_trade_pct: float = Field(default=0.4, gt=0.05, le=2.5)
    max_daily_risk_budget_pct: float = Field(default=1.2, gt=0.1, le=10.0)
    max_open_risk_pct: float = Field(default=1.5, gt=0.1, le=10.0)
    max_daily_loss_pct: float = Field(default=2.0, gt=0.1, le=10.0)
    max_overall_drawdown_pct: float = Field(default=5.0, gt=0.5, le=25.0)
    max_consecutive_losses: int = Field(default=3, ge=1, le=20)
    max_trades_per_day: int = Field(default=6, ge=1, le=100)
    max_open_positions: int = Field(default=3, ge=1, le=20)
    max_lot_size: float = Field(default=20.0, gt=0.0, le=100.0)
    min_opportunity_score: float = Field(default=72.0, ge=40.0, le=95.0)
    min_reward_risk: float = Field(default=1.8, ge=1.0, le=5.0)
    # Daily profit target
    daily_profit_target_enabled: bool = True
    daily_profit_target_mode: ProfitTargetMode = ProfitTargetMode.PERCENTAGE
    daily_profit_target_pct: float = Field(default=1.5, gt=0.05, le=20.0)
    daily_profit_target_currency: float = Field(default=1500.0, gt=1.0, le=1_000_000.0)
    daily_profit_trigger_method: ProfitTriggerMethod = (
        ProfitTriggerMethod.TOTAL_EQUITY_PROFIT_INCLUDING_FLOATING
    )
    on_profit_target_behavior: ProfitTargetBehavior = (
        ProfitTargetBehavior.STOP_NEW_ENTRIES_MANAGE_OPEN
    )
    confirm_auto_close_on_target: bool = False
    # Daily loss behavior
    on_daily_loss_behavior: DailyLossBehavior = DailyLossBehavior.STOP_NEW_ENTRIES_MANAGE_OPEN
    # Session & timezone
    timezone: str = "Asia/Kolkata"
    trading_day_start_hhmm: str = "00:00"
    trading_day_end_hhmm: str = "23:59"
    allowed_sessions: list[str] = Field(
        default_factory=lambda: ["ASIAN", "LONDON", "LONDON_NY_OVERLAP", "NEW_YORK"]
    )
    # Audit
    updated_by: str = "SYSTEM_DEFAULT"
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    change_reason: str = "Initialized authoritative CONSERVATIVE risk configuration"


class DailyLedgerState(BaseModel):
    trading_day_key: str
    timezone: str = "Asia/Kolkata"
    start_of_day_equity: float = 0.0
    high_water_mark_equity: float = 0.0
    current_equity: float = 0.0
    current_balance: float = 0.0
    realized_net_pnl_today: float = 0.0
    floating_pnl: float = 0.0
    total_daily_pnl: float = 0.0
    daily_loss_used_usd: float = 0.0
    daily_loss_limit_usd: float = 0.0
    remaining_daily_loss_usd: float = 0.0
    daily_risk_budget_usd: float = 0.0
    open_position_risk_usd: float = 0.0
    remaining_daily_risk_usd: float = 0.0
    daily_profit_target_usd: float = 0.0
    remaining_profit_target_usd: float = 0.0
    profit_target_progress_pct: float = 0.0
    daily_drawdown_pct: float = 0.0
    overall_drawdown_pct: float = 0.0
    consecutive_losses: int = 0
    executed_trades_today: int = 0
    lock_state: DailyLockState = DailyLockState.UNLOCKED
    lock_reason: str | None = None
    locked_at_utc: str | None = None
    config_version: int = 1
    limitation_note: str = (
        "Configured maximum loss is a software risk-control threshold, not a guaranteed "
        "absolute loss ceiling; price gaps, slippage, execution delays, or disconnects can "
        "cause losses beyond the configured threshold."
    )


def trading_day_key_for_dt(dt_utc: datetime, tz_name: str = "Asia/Kolkata") -> str:
    """Convert a UTC datetime to YYYY-MM-DD in the configured trading-day timezone."""
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=UTC)
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    return dt_utc.astimezone(tz).date().isoformat()


class AuthoritativeRiskManager:
    """Manages versioned AuthoritativeRiskConfig and persistent DailyLedgerState in SQLite."""

    def __init__(self, sqlite: Any | None = None) -> None:
        self.sqlite = sqlite
        self.config = AuthoritativeRiskConfig()
        self.ledger: DailyLedgerState | None = None
        self.audit_log: list[dict[str, Any]] = []
        self._ensure_tables()
        self._load_persisted()

    def _ensure_tables(self) -> None:
        if self.sqlite is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS authoritative_risk_config (
                        id TEXT PRIMARY KEY,
                        config_version INTEGER NOT NULL,
                        payload_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS authoritative_risk_audit (
                        audit_id TEXT PRIMARY KEY,
                        config_version INTEGER NOT NULL,
                        updated_by TEXT NOT NULL,
                        change_reason TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        timestamp_utc TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS daily_risk_ledger (
                        id TEXT PRIMARY KEY,
                        trading_day_key TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL
                    );
                    """
                )
        except Exception as exc:
            logger.warning("AuthoritativeRiskManager table setup skipped: {}", exc)

    def _load_persisted(self) -> None:
        if self.sqlite is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                row = conn.execute(
                    "SELECT payload_json FROM authoritative_risk_config WHERE id='singleton'"
                ).fetchone()
                if row:
                    self.config = AuthoritativeRiskConfig.model_validate_json(row["payload_json"])
                lrow = conn.execute(
                    "SELECT payload_json FROM daily_risk_ledger WHERE id='singleton'"
                ).fetchone()
                if lrow:
                    self.ledger = DailyLedgerState.model_validate_json(lrow["payload_json"])
                arows = conn.execute(
                    "SELECT * FROM authoritative_risk_audit ORDER BY timestamp_utc DESC LIMIT 30"
                ).fetchall()
                self.audit_log = [dict(r) for r in arows]
        except Exception as exc:
            logger.warning("AuthoritativeRiskManager load skipped: {}", exc)

    def _persist_config(self) -> None:
        if self.sqlite is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO authoritative_risk_config
                        (id, config_version, payload_json, updated_at_utc)
                    VALUES ('singleton', ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        config_version = excluded.config_version,
                        payload_json = excluded.payload_json,
                        updated_at_utc = excluded.updated_at_utc;
                    """,
                    (
                        self.config.config_version,
                        self.config.model_dump_json(),
                        self.config.updated_at_utc,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO authoritative_risk_audit
                        (audit_id, config_version, updated_by, change_reason,
                         payload_json, timestamp_utc)
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (
                        f"raud_{uuid.uuid4().hex[:10]}",
                        self.config.config_version,
                        self.config.updated_by,
                        self.config.change_reason,
                        self.config.model_dump_json(),
                        self.config.updated_at_utc,
                    ),
                )
        except Exception as exc:
            logger.warning("AuthoritativeRiskManager persist config skipped: {}", exc)

    def _persist_ledger(self) -> None:
        if self.sqlite is None or self.ledger is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO daily_risk_ledger
                        (id, trading_day_key, payload_json, updated_at_utc)
                    VALUES ('singleton', ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        trading_day_key = excluded.trading_day_key,
                        payload_json = excluded.payload_json,
                        updated_at_utc = excluded.updated_at_utc;
                    """,
                    (
                        self.ledger.trading_day_key,
                        self.ledger.model_dump_json(),
                        datetime.now(UTC).isoformat(),
                    ),
                )
        except Exception as exc:
            logger.warning("AuthoritativeRiskManager persist ledger skipped: {}", exc)

    def update_config(
        self,
        updates: dict[str, Any],
        updated_by: str = "OPERATOR",
        reason: str = "User updated authoritative risk settings",
    ) -> AuthoritativeRiskConfig:
        if (
            updates.get("on_profit_target_behavior")
            == ProfitTargetBehavior.STOP_AND_REQUEST_CLOSE_ALL
        ):
            if not (
                updates.get("confirm_auto_close_on_target")
                or self.config.confirm_auto_close_on_target
            ):
                raise ValueError(
                    "Explicit confirm_auto_close_on_target=true is required to enable "
                    "auto-close on profit target."
                )
        merged = self.config.model_dump()
        merged.update(updates)
        merged["config_version"] = self.config.config_version + 1
        merged["updated_by"] = updated_by
        merged["updated_at_utc"] = datetime.now(UTC).isoformat()
        merged["change_reason"] = reason
        self.config = AuthoritativeRiskConfig.model_validate(merged)
        self._persist_config()
        self.audit_log.insert(
            0,
            {
                "config_version": self.config.config_version,
                "updated_by": updated_by,
                "change_reason": reason,
                "timestamp_utc": self.config.updated_at_utc,
            },
        )
        return self.config

    def evaluate_daily_state(
        self,
        *,
        current_equity: float,
        current_balance: float,
        realized_net_pnl_today: float,
        open_position_risk_usd: float,
        consecutive_losses: int,
        executed_trades_today: int,
        now_utc: datetime | None = None,
        expected_config_version: int | None = None,
    ) -> DailyLedgerState:
        """Compute daily P&L, drawdown, profit target, and persistent lock state."""
        now = now_utc or datetime.now(UTC)
        day_key = trading_day_key_for_dt(now, self.config.timezone)

        if (
            expected_config_version is not None
            and expected_config_version != self.config.config_version
        ):
            if self.ledger is None:
                self.ledger = DailyLedgerState(
                    trading_day_key=day_key, timezone=self.config.timezone
                )
            self.ledger.lock_state = DailyLockState.CONFIG_VERSION_MISMATCH
            self.ledger.lock_reason = (
                f"Config version mismatch: expected v{expected_config_version}, "
                f"authoritative v{self.config.config_version}."
            )
            self._persist_ledger()
            return self.ledger

        prev = self.ledger
        if current_equity <= 0.0:
            if current_balance > 0.0:
                current_equity = current_balance
            elif prev is not None:
                return prev

        if prev is None or prev.trading_day_key != day_key:
            # New trading day: preserve HWM & reset daily lock/reference equity ONLY on day rollover
            inferred_start = (
                (current_equity - realized_net_pnl_today)
                if (prev is None and current_equity > 0 and realized_net_pnl_today != 0.0)
                else (current_equity if current_equity > 0 else current_balance)
            )
            hwm = max(prev.high_water_mark_equity if prev else 0.0, current_equity, inferred_start)
            start_eq = inferred_start
            prev_lock = DailyLockState.UNLOCKED
            prev_reason = None
            prev_locked_at = None
            # Overall drawdown lock persists across days until explicit review
            if prev and prev.lock_state == DailyLockState.MAX_DRAWDOWN_LOCKED:
                prev_lock = DailyLockState.MAX_DRAWDOWN_LOCKED
                prev_reason = prev.lock_reason
                prev_locked_at = prev.locked_at_utc
        else:
            start_eq = prev.start_of_day_equity if prev.start_of_day_equity > 0 else current_equity
            hwm = max(prev.high_water_mark_equity, current_equity, start_eq)
            prev_lock = prev.lock_state
            prev_reason = prev.lock_reason
            prev_locked_at = prev.locked_at_utc

        floating = round(current_equity - current_balance, 2)
        total_daily_pnl = round(current_equity - start_eq, 2) if start_eq > 0 else 0.0
        daily_dd_pct = (
            round(max(0.0, (start_eq - current_equity) / start_eq * 100.0), 3)
            if start_eq > 0
            else 0.0
        )
        overall_dd_pct = (
            round(max(0.0, (hwm - current_equity) / hwm * 100.0), 3) if hwm > 0 else 0.0
        )

        daily_loss_limit_usd = round(start_eq * (self.config.max_daily_loss_pct / 100.0), 2)
        daily_loss_used_usd = round(max(0.0, start_eq - current_equity), 2)
        remaining_daily_loss_usd = round(max(0.0, daily_loss_limit_usd - daily_loss_used_usd), 2)

        daily_risk_budget_usd = round(start_eq * (self.config.max_daily_risk_budget_pct / 100.0), 2)
        remaining_daily_risk_usd = round(
            max(0.0, daily_risk_budget_usd - open_position_risk_usd - daily_loss_used_usd), 2
        )

        if self.config.daily_profit_target_mode == ProfitTargetMode.CURRENCY:
            target_usd = round(self.config.daily_profit_target_currency, 2)
        else:
            target_usd = round(start_eq * (self.config.daily_profit_target_pct / 100.0), 2)

        eval_profit = (
            realized_net_pnl_today
            if self.config.daily_profit_trigger_method
            == ProfitTriggerMethod.REALIZED_NET_PROFIT_ONLY
            else total_daily_pnl
        )
        progress_pct = (
            round((eval_profit / max(target_usd, 1e-6)) * 100.0, 2) if target_usd > 0 else 0.0
        )
        rem_target_usd = round(max(0.0, target_usd - eval_profit), 2)

        lock_state = prev_lock
        lock_reason = prev_reason
        locked_at = prev_locked_at

        # Auto-heal bogus $0.00 equity snapshot lock when real equity is healthy
        if (
            lock_state == DailyLockState.MAX_DRAWDOWN_LOCKED
            and lock_reason
            and "Current $0.00" in lock_reason
            and current_equity > 0.0
            and overall_dd_pct < self.config.max_overall_drawdown_pct
        ):
            lock_state = DailyLockState.UNLOCKED
            lock_reason = None
            locked_at = None

        # Persistent locks: never clear on restart or transient equity bounce within same day
        if lock_state == DailyLockState.UNLOCKED and current_equity > 0.0:
            if overall_dd_pct >= self.config.max_overall_drawdown_pct:
                lock_state = DailyLockState.MAX_DRAWDOWN_LOCKED
                lock_reason = (
                    f"Overall drawdown {overall_dd_pct:.2f}% >= "
                    f"{self.config.max_overall_drawdown_pct:.2f}% "
                    f"(HWM ${hwm:.2f}, Current ${current_equity:.2f})"
                )
                locked_at = now.isoformat()
            elif daily_dd_pct >= self.config.max_daily_loss_pct:
                lock_state = DailyLockState.DAILY_LOSS_LIMIT_REACHED
                lock_reason = (
                    f"Daily loss {daily_dd_pct:.2f}% (${daily_loss_used_usd:.2f}) >= "
                    f"limit {self.config.max_daily_loss_pct:.2f}% (${daily_loss_limit_usd:.2f})"
                )
                locked_at = now.isoformat()
            elif (
                self.config.daily_profit_target_enabled
                and target_usd > 0
                and eval_profit >= target_usd
            ):
                lock_state = DailyLockState.DAILY_PROFIT_TARGET_REACHED
                lock_reason = (
                    f"Daily profit target reached: ${eval_profit:.2f} >= ${target_usd:.2f} "
                    f"({self.config.daily_profit_trigger_method.value})"
                )
                locked_at = now.isoformat()
            elif consecutive_losses >= self.config.max_consecutive_losses:
                lock_state = DailyLockState.CONSECUTIVE_LOSSES_PAUSED
                lock_reason = (
                    f"Consecutive losses {consecutive_losses} >= "
                    f"limit {self.config.max_consecutive_losses}"
                )
                locked_at = now.isoformat()
            elif executed_trades_today >= self.config.max_trades_per_day:
                lock_state = DailyLockState.MAX_DAILY_TRADES_REACHED
                lock_reason = (
                    f"Executed trades today {executed_trades_today} >= "
                    f"limit {self.config.max_trades_per_day}"
                )
                locked_at = now.isoformat()

        self.ledger = DailyLedgerState(
            trading_day_key=day_key,
            timezone=self.config.timezone,
            start_of_day_equity=round(start_eq, 2),
            high_water_mark_equity=round(hwm, 2),
            current_equity=round(current_equity, 2),
            current_balance=round(current_balance, 2),
            realized_net_pnl_today=round(realized_net_pnl_today, 2),
            floating_pnl=floating,
            total_daily_pnl=total_daily_pnl,
            daily_loss_used_usd=daily_loss_used_usd,
            daily_loss_limit_usd=daily_loss_limit_usd,
            remaining_daily_loss_usd=remaining_daily_loss_usd,
            daily_risk_budget_usd=daily_risk_budget_usd,
            open_position_risk_usd=round(open_position_risk_usd, 2),
            remaining_daily_risk_usd=remaining_daily_risk_usd,
            daily_profit_target_usd=target_usd,
            remaining_profit_target_usd=rem_target_usd,
            profit_target_progress_pct=progress_pct,
            daily_drawdown_pct=daily_dd_pct,
            overall_drawdown_pct=overall_dd_pct,
            consecutive_losses=consecutive_losses,
            executed_trades_today=executed_trades_today,
            lock_state=lock_state,
            lock_reason=lock_reason,
            locked_at_utc=locked_at,
            config_version=self.config.config_version,
        )
        self._persist_ledger()
        return self.ledger

    def reset_overall_or_consecutive_lock(
        self, reason: str = "Explicit operator review"
    ) -> DailyLedgerState | None:
        """Allow explicit review reset for MAX_DRAWDOWN_LOCKED / CONSECUTIVE_LOSSES_PAUSED only.
        Never permits clearing DAILY_LOSS_LIMIT_REACHED on the same trading day.
        """
        if self.ledger is None:
            return None
        if self.ledger.lock_state == DailyLockState.DAILY_LOSS_LIMIT_REACHED:
            raise ValueError(
                "Daily loss limit lock cannot be manually cleared within the same trading day."
            )
        self.ledger.lock_state = DailyLockState.UNLOCKED
        self.ledger.lock_reason = None
        self.ledger.locked_at_utc = None
        self._persist_ledger()
        logger.info("AuthoritativeRiskManager lock reviewed & reset: {}", reason)
        return self.ledger

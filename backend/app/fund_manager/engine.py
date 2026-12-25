"""AI Autonomous Fund Manager Coordinator & Full-Day State Machine."""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

from app.execution.models import ExecutionMode
from app.fund_manager.allocator import StrategyAllocator
from app.fund_manager.models import (
    FundManagerDecisionRecord,
    FundManagerOverview,
    FundManagerState,
    InternalSignalRecord,
    LiveReadinessCheckItem,
    LiveReadinessReport,
    PerformanceFilter,
    RiskProfileConfig,
    RiskProfileName,
)
from app.fund_manager.performance import build_performance_report
from app.risk.models import RiskValidationRequest

RISK_PROFILE_PRESETS: dict[RiskProfileName, dict[str, Any]] = {
    RiskProfileName.CONSERVATIVE: {
        "risk_per_trade_pct": 0.4,
        "max_open_risk_pct": 1.5,
        "max_open_positions": 3,
        "max_daily_drawdown_pct": 2.0,
        "max_correlation_cluster": 1,
        "min_opportunity_score": 72.0,
        "min_rr_ratio": 1.8,
    },
    RiskProfileName.BALANCED: {
        "risk_per_trade_pct": 0.75,
        "max_open_risk_pct": 3.0,
        "max_open_positions": 5,
        "max_daily_drawdown_pct": 3.0,
        "max_correlation_cluster": 2,
        "min_opportunity_score": 65.0,
        "min_rr_ratio": 1.5,
    },
    RiskProfileName.AGGRESSIVE: {
        "risk_per_trade_pct": 1.25,
        "max_open_risk_pct": 5.0,
        "max_open_positions": 8,
        "max_daily_drawdown_pct": 4.5,
        "max_correlation_cluster": 3,
        "min_opportunity_score": 60.0,
        "min_rr_ratio": 1.3,
    },
}


class AutonomousFundManager:
    """Central coordinator orchestrating M01-M24 in MT5_DEMO mode."""

    def __init__(self, services: Any) -> None:
        self.services = services
        self.state: FundManagerState = FundManagerState.STOPPED
        self.auto_enabled: bool = False
        self.paused: bool = False
        self.operating_mode: str = "AUTONOMOUS_DEMO"  # SCAN_ONLY | SIGNAL_APPROVAL | AUTONOMOUS_DEMO
        self.risk_profile: RiskProfileConfig = RiskProfileConfig()
        self.allocator = StrategyAllocator()
        self._loop_task: asyncio.Task[None] | None = None
        self._cycle_lock = asyncio.Lock()

        self.last_scan_utc: str | None = None
        self.last_successful_trade_utc: str | None = None
        self.last_opportunity_utc: str | None = None
        self.next_scan_utc: str | None = None
        self.worker_heartbeat_utc: str | None = None
        self.last_cycle_duration_ms: float = 0.0
        self.last_cycle_outcome: str = "IDLE"
        self.last_cycle_scan_id: str | None = None
        self.last_cycle_stage: str = "STOPPED"
        self.cycles_completed: int = 0
        self.scans_completed: int = 0
        self.signals_generated: int = 0
        self.signals_rejected: int = 0
        self.orders_requested: int = 0
        self.orders_accepted: int = 0
        self.orders_rejected: int = 0
        self.consecutive_errors: int = 0
        self.safety_halt_reason: str | None = None
        self.cooldown_reason: str | None = None
        self.current_symbol: str | None = None
        self.current_timeframe: str | None = None
        self.buy_signals: int = 0
        self.sell_signals: int = 0
        self.wait_signals: int = 0
        self.pre_m18_rejections: int = 0
        self.m18_approvals: int = 0
        self.m18_rejections: int = 0
        self.top_rejection_reason: str | None = None
        self.current_pipeline_blocker: str | None = None
        self.critical_risk_warnings: list[str] = []
        self._known_open_tickets: set[int] = set()
        self._close_triggered_immediate_scan: bool = False
        self.last_trade_by_symbol: dict[str, datetime] = {}
        self.decisions: list[FundManagerDecisionRecord] = []
        self.internal_signals: list[InternalSignalRecord] = []
        self.trade_mgmt_actions: list[dict[str, Any]] = []
        self._last_error: str | None = None

    async def start(self) -> None:
        """Initialize persistent tables and reconcile open MT5 positions."""
        self.state = FundManagerState.INITIALIZING
        self._ensure_tables()
        self._restore_state()
        try:
            exe = getattr(self.services, "execution", None)
            if exe is not None and hasattr(exe, "reconcile_once"):
                res_rec = exe.reconcile_once()
                if asyncio.iscoroutine(res_rec):
                    await res_rec
        except Exception as exc:
            logger.warning("FundManager initial MT5 reconciliation warning: {}", exc)
        if not self.auto_enabled:
            self.state = FundManagerState.STOPPED
        self._record_decision(
            "STARTUP", detail="FundManager initialized & reconciled (auto_enabled=False)"
        )
        logger.info("AI Autonomous Fund Manager initialized (state={}).", self.state.value)

    async def shutdown(self) -> None:
        await self.stop_auto(reason="FastAPI shutdown")

    def _ensure_tables(self) -> None:
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return
        try:
            with sqlite.transaction() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS fund_manager_state (
                        id TEXT PRIMARY KEY,
                        state TEXT NOT NULL,
                        auto_enabled INTEGER NOT NULL,
                        paused INTEGER NOT NULL,
                        profile_json TEXT NOT NULL,
                        metrics_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS fund_manager_decisions (
                        decision_id TEXT PRIMARY KEY,
                        timestamp_utc TEXT NOT NULL,
                        state TEXT NOT NULL,
                        action TEXT NOT NULL,
                        symbol TEXT,
                        strategy_id TEXT,
                        detail TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS fund_manager_signals (
                        signal_id TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        created_at_utc TEXT NOT NULL
                    );
                    """
                )
        except Exception as exc:
            logger.warning("FundManager table setup skipped: {}", exc)

    def _persist_state(self) -> None:
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return
        try:
            metrics = {
                "cycles_completed": self.cycles_completed,
                "scans_completed": self.scans_completed,
                "signals_generated": self.signals_generated,
                "signals_rejected": self.signals_rejected,
                "orders_requested": self.orders_requested,
                "orders_accepted": self.orders_accepted,
                "orders_rejected": self.orders_rejected,
                "last_scan_utc": self.last_scan_utc,
                "last_successful_trade_utc": self.last_successful_trade_utc,
            }
            with sqlite.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO fund_manager_state
                        (id, state, auto_enabled, paused, profile_json,
                         metrics_json, updated_at_utc)
                    VALUES ('singleton', ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        state = excluded.state,
                        auto_enabled = excluded.auto_enabled,
                        paused = excluded.paused,
                        profile_json = excluded.profile_json,
                        metrics_json = excluded.metrics_json,
                        updated_at_utc = excluded.updated_at_utc;
                    """,
                    (
                        self.state.value,
                        1 if self.auto_enabled else 0,
                        1 if self.paused else 0,
                        self.risk_profile.model_dump_json(),
                        json.dumps(metrics),
                        datetime.now(UTC).isoformat(),
                    ),
                )
        except Exception:
            pass

    def _restore_state(self) -> None:
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return
        try:
            with sqlite.connect() as conn:
                row = conn.execute(
                    "SELECT * FROM fund_manager_state WHERE id='singleton'"
                ).fetchone()
                if row:
                    self.risk_profile = RiskProfileConfig.model_validate_json(row["profile_json"])
                    m = json.loads(row["metrics_json"])
                    self.cycles_completed = int(m.get("cycles_completed", 0))
                    self.scans_completed = int(m.get("scans_completed", 0))
                    self.signals_generated = int(m.get("signals_generated", 0))
                    self.signals_rejected = int(m.get("signals_rejected", 0))
                    self.orders_requested = int(m.get("orders_requested", 0))
                    self.orders_accepted = int(m.get("orders_accepted", 0))
                    self.orders_rejected = int(m.get("orders_rejected", 0))
                    self.last_scan_utc = m.get("last_scan_utc")
                    self.last_successful_trade_utc = m.get("last_successful_trade_utc")
                dec_rows = conn.execute(
                    "SELECT * FROM fund_manager_decisions ORDER BY timestamp_utc DESC LIMIT 40"
                ).fetchall()
                self.decisions = [
                    FundManagerDecisionRecord(
                        decision_id=r["decision_id"],
                        timestamp_utc=r["timestamp_utc"],
                        state=FundManagerState(r["state"]),
                        action=r["action"],
                        symbol=r["symbol"],
                        strategy_id=r["strategy_id"],
                        detail=r["detail"],
                    )
                    for r in dec_rows
                ]
                sig_rows = conn.execute(
                    "SELECT payload_json FROM fund_manager_signals "
                    "ORDER BY created_at_utc DESC LIMIT 50"
                ).fetchall()
                self.internal_signals = [
                    InternalSignalRecord.model_validate_json(r["payload_json"]) for r in sig_rows
                ]
        except Exception:
            pass

    def _record_decision(
        self,
        action: str,
        detail: str,
        symbol: str | None = None,
        strategy_id: str | None = None,
    ) -> None:
        rec = FundManagerDecisionRecord(
            decision_id=f"fmd_{uuid.uuid4().hex[:10]}",
            timestamp_utc=datetime.now(UTC).isoformat(),
            state=self.state,
            action=action,
            symbol=symbol,
            strategy_id=strategy_id,
            detail=detail,
        )
        self.decisions.insert(0, rec)
        self.decisions = self.decisions[:60]
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is not None:
            try:
                with sqlite.transaction() as conn:
                    conn.execute(
                        """
                        INSERT INTO fund_manager_decisions
                            (decision_id, timestamp_utc, state, action, symbol, strategy_id, detail)
                        VALUES (?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            rec.decision_id,
                            rec.timestamp_utc,
                            rec.state.value,
                            rec.action,
                            rec.symbol,
                            rec.strategy_id,
                            rec.detail,
                        ),
                    )
            except Exception:
                pass

    def _persist_signal(self, sig: InternalSignalRecord) -> None:
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return
        try:
            with sqlite.transaction() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO fund_manager_signals
                        (signal_id, payload_json, created_at_utc)
                    VALUES (?, ?, ?);
                    """,
                    (sig.signal_id, sig.model_dump_json(), sig.created_at_utc),
                )
        except Exception:
            pass

    def _evaluate_authoritative_daily_ledger(
        self, acct: dict[str, Any], open_risk_usd: float = 0.0
    ) -> Any | None:
        ra = getattr(self.services, "risk_authority", None)
        if ra is None:
            return None
        from app.risk.authority import trading_day_key_for_dt

        exe = self.services.execution
        raw_trades = getattr(exe, "trades", []) or []
        trades_list = list(raw_trades.values() if isinstance(raw_trades, dict) else raw_trades)
        today_key = trading_day_key_for_dt(datetime.now(UTC), ra.config.timezone)
        mode_val = exe.settings.execution_mode.value

        today_realized = 0.0
        consec_losses = 0
        for t in trades_list:
            td = t.model_dump(mode="json") if hasattr(t, "model_dump") else dict(t)
            if str(td.get("execution_mode", "")) != mode_val:
                continue
            pnl = float(td.get("realized_pnl", 0.0) or 0.0)
            if pnl < 0:
                consec_losses += 1
            elif pnl > 0:
                consec_losses = 0
            c_ts = td.get("closed_at_utc")
            if c_ts:
                try:
                    dt = datetime.fromisoformat(str(c_ts).replace("Z", "+00:00"))
                    if trading_day_key_for_dt(dt, ra.config.timezone) == today_key:
                        today_realized += pnl
                except Exception:
                    pass

        raw_orders = getattr(exe, "orders", {}) or {}
        orders_list = list(raw_orders.values() if isinstance(raw_orders, dict) else raw_orders)
        exec_today = 0
        for o in orders_list:
            od = o.model_dump(mode="json") if hasattr(o, "model_dump") else dict(o)
            if str(od.get("execution_mode", "")) != mode_val:
                continue
            if str(od.get("status", "")) not in ("FILLED", "PARTIAL_FILL"):
                continue
            o_ts = od.get("created_at_utc")
            if o_ts:
                try:
                    dt = datetime.fromisoformat(str(o_ts).replace("Z", "+00:00"))
                    if trading_day_key_for_dt(dt, ra.config.timezone) == today_key:
                        exec_today += 1
                except Exception:
                    pass

        eq = float(acct.get("equity", 0.0) or 0.0)
        bal = float(acct.get("balance", eq) or eq)
        return ra.evaluate_daily_state(
            current_equity=eq,
            current_balance=bal,
            realized_net_pnl_today=today_realized,
            open_position_risk_usd=open_risk_usd,
            consecutive_losses=consec_losses,
            executed_trades_today=exec_today,
        )

    async def start_auto(
        self, mode: str = "AUTONOMOUS_DEMO", confirm_demo: bool = True
    ) -> dict[str, Any]:
        mode_norm = str(mode or "AUTONOMOUS_DEMO").strip().upper()
        if mode_norm not in ("SCAN_ONLY", "SIGNAL_APPROVAL", "AUTONOMOUS_DEMO"):
            mode_norm = "AUTONOMOUS_DEMO"

        worker = getattr(self, "_worker_task", None)
        if (
            self.auto_enabled
            and worker is not None
            and not worker.done()
            and self.state not in (FundManagerState.STOPPED, FundManagerState.SAFETY_HALT, FundManagerState.STOPPING)
        ):
            self.operating_mode = mode_norm
            self.paused = False
            return {
                "started": True,
                "already_running": True,
                "state": self.state.value,
                "operating_mode": self.operating_mode,
                "hunter_enabled": True,
                "cycles_completed": self.cycles_completed,
                "worker_heartbeat_utc": self.worker_heartbeat_utc or datetime.now(UTC).isoformat(),
            }

        self.operating_mode = mode_norm

        exe = self.services.execution
        if (
            exe.settings.execution_mode == ExecutionMode.MT5_LIVE
            or exe.settings.allow_live_execution
        ):
            reason = "MT5_LIVE autonomous trading is disabled (MT5_DEMO only)."
            self._trigger_safety_halt(reason)
            return {
                "started": False,
                "state": self.state.value,
                "blocker_code": "LIVE_MODE_BLOCKED",
                "affected_module": "M19 Execution",
                "reason": reason,
                "corrective_action": "Switch execution_mode to MT5_DEMO and set live_enabled=false.",
            }

        self.state = FundManagerState.PREFLIGHT
        mt5_h = exe.mt5.health_check()
        if mt5_h.get("status") != "connected":
            reason = "MT5 terminal is not connected; resolve before starting."
            self._trigger_safety_halt(reason)
            return {
                "started": False,
                "state": self.state.value,
                "blocker_code": "MT5_DISCONNECTED",
                "affected_module": "M01 MT5 Bridge",
                "reason": reason,
                "corrective_action": "Open MetaTrader 5 desktop terminal and log into your DEMO account.",
            }

        risk_ov = exe.risk_engine.get_overview()
        if risk_ov.get("global_emergency_stop"):
            reason = "M18 Global Emergency Stop is active."
            self._trigger_safety_halt(reason)
            return {
                "started": False,
                "state": self.state.value,
                "blocker_code": "KILL_SWITCH_ACTIVE",
                "affected_module": "M18 Risk Engine",
                "reason": reason,
                "corrective_action": "Reset the M18 Emergency Kill Switch in Risk Firewall before starting.",
            }

        acct = mt5_h.get("account") or {}
        if float(acct.get("equity", 0.0) or 0.0) <= 0.0:
            acct = exe.mt5.get_account_info() or acct
        if mode_norm == "AUTONOMOUS_DEMO":
            open_risk, _, _ = self._audit_open_positions_risk(acct)
            ledger = self._evaluate_authoritative_daily_ledger(acct, open_risk)
            if ledger is not None and str(ledger.lock_state) != "UNLOCKED":
                reason = ledger.lock_reason or str(ledger.lock_state)
                self._trigger_safety_halt(reason)
                return {
                    "started": False,
                    "state": self.state.value,
                    "lock_state": ledger.lock_state.value,
                    "blocker_code": ledger.lock_state.value,
                    "affected_module": "M18 Authoritative Risk",
                    "reason": reason,
                    "corrective_action": "Daily risk/trade lock active. Wait for trading-day reset or review Risk Firewall.",
                }

        # Duplicate worker prevention
        if self._loop_task is not None and not self._loop_task.done() and self.auto_enabled:
            self.worker_heartbeat_utc = datetime.now(UTC).isoformat()
            return {
                "started": True,
                "already_running": True,
                "state": self.state.value,
                "operating_mode": self.operating_mode,
                "worker_heartbeat_utc": self.worker_heartbeat_utc,
            }

        if hasattr(self.services, "sync_authoritative_risk"):
            self.services.sync_authoritative_risk()

        # Initialize market universe & scanner & Opportunity Hunter
        self.state = FundManagerState.INITIALIZING_MARKET_UNIVERSE
        md = getattr(self.services, "market_data", None)
        if md is not None and hasattr(md, "discover_symbols"):
            try:
                await md.discover_symbols(include_hidden=True, refresh=False)
            except Exception:
                pass

        self.state = FundManagerState.INITIALIZING_HUNTER
        opp = getattr(self.services, "opportunities", None)
        if opp is not None:
            if hasattr(opp, "hunter_config"):
                opp.hunter_config.hunter_enabled = True
                opp.hunter_config.auto_execute_demo = (
                    mode_norm == "AUTONOMOUS_DEMO" and bool(confirm_demo)
                )
            if hasattr(opp, "start_hunter_loop"):
                try:
                    opp.start_hunter_loop()
                except Exception:
                    pass

        self.safety_halt_reason = None
        self.consecutive_errors = 0
        self.auto_enabled = True
        self.paused = False
        self.worker_heartbeat_utc = datetime.now(UTC).isoformat()
        self.state = FundManagerState.RUNNING
        self._record_decision(
            "AUTO_START",
            f"Continuous Fund Manager started ({self.operating_mode}, hunter=ON).",
        )
        self._persist_state()
        if self._loop_task is None or self._loop_task.done():
            self._loop_task = asyncio.create_task(self._run_loop())

        try:
            from app.voice.speech_queue import SpeechPriority, record_task_event

            acct_cur = str(acct.get("currency", "USD"))
            record_task_event(
                task_id=f"fm-init-{int(datetime.now(UTC).timestamp())}",
                task_type="FUND_MANAGER",
                source_module="FUND_MANAGER",
                action_name=f"Autonomous {mode_norm} Startup",
                stage="COMPLETED",
                status="COMPLETED",
                result_summary=f"MT5 DEMO connected ({acct_cur}), Hunter ON, M18 Risk ready, Worker RUNNING.",
                speak_text=(
                    f"Namaste! Autonomous {mode_norm.replace('_', ' ')} trading successfully start ho gayi hai. "
                    f"MT5 {acct_cur} DEMO account connected hai, M18 risk engine aur opportunity hunter active hain."
                ),
                speak_text_en=(
                    f"Autonomous {mode_norm} trading started. MT5 {acct_cur} DEMO verified, "
                    "M18 risk engine and Opportunity Hunter are active."
                ),
                priority=SpeechPriority.HIGH,
                cooldown_sec=3.0,
            )
        except Exception:
            pass

        return {
            "started": True,
            "state": self.state.value,
            "operating_mode": self.operating_mode,
            "hunter_enabled": True,
            "worker_heartbeat_utc": self.worker_heartbeat_utc,
        }

    def _trigger_safety_halt(self, reason: str) -> None:
        self.auto_enabled = False
        self.paused = False
        self.next_scan_utc = None
        self.safety_halt_reason = reason
        self._last_error = reason
        self.state = FundManagerState.SAFETY_HALT
        self._record_decision("SAFETY_HALT", reason)
        self._persist_state()

    async def pause_auto(self) -> dict[str, Any]:
        self.paused = True
        self.state = FundManagerState.PAUSED
        self._record_decision("PAUSE", "New entries paused; open position monitoring preserved.")
        self._persist_state()
        return {"paused": True, "state": self.state.value}

    async def resume_auto(self) -> dict[str, Any]:
        if self.state == FundManagerState.SAFETY_HALT:
            exe = self.services.execution
            mt5_h = exe.mt5.health_check()
            if exe.settings.execution_mode == ExecutionMode.MT5_LIVE:
                return {"paused": False, "state": self.state.value, "reason": "LIVE mode blocked."}
            if mt5_h.get("status") != "connected":
                return {
                    "paused": False,
                    "state": self.state.value,
                    "reason": "MT5 still disconnected; resolve fault before resuming.",
                }
            self.safety_halt_reason = None
            return await self.start_auto()
        if not self.auto_enabled:
            return await self.start_auto()
        self.paused = False
        self.state = FundManagerState.SCANNING
        self._record_decision("RESUME", "Autonomous DEMO Fund Manager resumed.")
        self._persist_state()
        return {"paused": False, "state": self.state.value}

    async def stop_auto(self, reason: str = "Operator stopped Auto Trading") -> dict[str, Any]:
        self.state = FundManagerState.STOPPING
        self.auto_enabled = False
        self.paused = False
        if self._loop_task and not self._loop_task.done():
            self._loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loop_task
        self._loop_task = None
        self.next_scan_utc = None
        self.state = FundManagerState.STOPPED
        self._record_decision("STOP", f"{reason} (existing positions kept open).")
        self._persist_state()
        return {"stopped": True, "state": self.state.value}

    async def emergency_stop(self) -> dict[str, Any]:
        await self.stop_auto(reason="EMERGENCY STOP activated")
        self.state = FundManagerState.RISK_LOCKED
        try:
            self.services.execution.risk_engine.activate_kill_switch(
                scope="GLOBAL", reason="Fund Manager Emergency Stop"
            )
        except Exception:
            pass
        self._record_decision("EMERGENCY_STOP", "Kill switch engaged; all new entries halted.")
        self._persist_state()
        return {"emergency_stopped": True, "state": self.state.value}

    async def restart_engine(self) -> dict[str, Any]:
        await self.stop_auto(reason="Restarting Fund Manager")
        return await self.start_auto()

    async def close_all_positions(self, confirm: bool = False) -> dict[str, Any]:
        if not confirm:
            return {
                "closed": False,
                "requires_confirmation": True,
                "message": "Set confirm=true to close all open positions.",
            }
        exe = self.services.execution
        closed_tickets: list[int] = []
        errors: list[str] = []
        for p in list(exe.positions.values()):
            if getattr(p, "status", "") != "OPEN":
                continue
            try:
                ok, msg = exe.pos_manager.close_position(p, reason="FUND_MANAGER_CLOSE_ALL")
                if ok:
                    closed_tickets.append(p.position_ticket)
                else:
                    errors.append(f"#{p.position_ticket}: {msg}")
            except Exception as exc:
                errors.append(f"#{p.position_ticket}: {exc}")
        self._record_decision(
            "CLOSE_ALL", f"Closed {len(closed_tickets)} positions; errors={len(errors)}"
        )
        return {"closed": True, "closed_tickets": closed_tickets, "errors": errors}

    def set_risk_profile(
        self, profile: RiskProfileName, custom: RiskProfileConfig | None = None
    ) -> RiskProfileConfig:
        if profile == RiskProfileName.CUSTOM and custom is not None:
            self.risk_profile = custom
            self.risk_profile.profile = RiskProfileName.CUSTOM
        else:
            preset = RISK_PROFILE_PRESETS.get(
                profile, RISK_PROFILE_PRESETS[RiskProfileName.BALANCED]
            )
            self.risk_profile = RiskProfileConfig(profile=profile, **preset)
        ra = getattr(self.services, "risk_authority", None)
        if ra is not None:
            ra.update_config(
                {
                    "max_risk_per_trade_pct": self.risk_profile.risk_per_trade_pct,
                    "max_open_risk_pct": self.risk_profile.max_open_risk_pct,
                    "max_open_positions": self.risk_profile.max_open_positions,
                    "max_daily_loss_pct": self.risk_profile.max_daily_drawdown_pct,
                    "min_opportunity_score": self.risk_profile.min_opportunity_score,
                    "min_reward_risk": self.risk_profile.min_rr_ratio,
                },
                updated_by="FUND_MANAGER_PROFILE",
                reason=f"Profile switched to {self.risk_profile.profile.value}",
            )
            if hasattr(self.services, "sync_authoritative_risk"):
                self.services.sync_authoritative_risk()
        self._record_decision(
            "RISK_PROFILE", f"Activated {self.risk_profile.profile.value} risk profile."
        )
        self._persist_state()
        return self.risk_profile

    def _audit_open_positions_risk(
        self, acct: dict[str, Any]
    ) -> tuple[float, dict[int, float], list[str]]:
        """Recalculate actual monetary risk at SL for every open MT5 position."""
        exe = self.services.execution
        equity = float(acct.get("equity", 0.0) or 0.0)
        per_trade_cap = (
            equity * (self.risk_profile.risk_per_trade_pct / 100.0) if equity > 0 else 0.0
        )
        max_open_cap = equity * (self.risk_profile.max_open_risk_pct / 100.0) if equity > 0 else 0.0
        total_risk = 0.0
        risk_map: dict[int, float] = {}
        warnings: list[str] = []

        open_positions = [p for p in exe.positions.values() if getattr(p, "status", "") == "OPEN"]
        live_mt5_map: dict[int, Any] = {}
        if exe.mt5 is not None and hasattr(exe.mt5, "positions_get"):
            try:
                for mp in exe.mt5.positions_get() or []:
                    tkt = int(
                        mp.get("ticket") if isinstance(mp, dict) else getattr(mp, "ticket", 0)
                    )
                    if tkt:
                        live_mt5_map[tkt] = mp
            except Exception:
                pass

        for p in open_positions:
            ticket = int(getattr(p, "position_ticket", 0) or 0)
            mp = live_mt5_map.get(ticket)
            sl = (
                (mp.get("sl") if isinstance(mp, dict) else getattr(mp, "sl", None))
                if mp is not None
                else None
            )
            if not sl:
                sl = (
                    getattr(p, "current_sl", None)
                    or getattr(p, "stop_loss", None)
                    or getattr(p, "requested_sl", None)
                )
            entry = float(
                (
                    (
                        mp.get("price_open")
                        if isinstance(mp, dict)
                        else getattr(mp, "price_open", 0.0)
                    )
                    if mp is not None
                    else 0.0
                )
                or getattr(p, "entry_price", 0.0)
                or getattr(p, "actual_fill_price", 0.0)
                or 0.0
            )
            vol = float(
                (
                    (mp.get("volume") if isinstance(mp, dict) else getattr(mp, "volume", 0.0))
                    if mp is not None
                    else 0.0
                )
                or getattr(p, "volume", 0.0)
                or 0.0
            )
            pos_risk = 0.0
            if sl is None or float(sl) <= 0:
                warnings.append(
                    f"CRITICAL RISK WARNING: Position #{ticket} ({p.symbol}) has NO Stop Loss."
                )
            elif exe.mt5 is not None and hasattr(exe.mt5, "order_calc_profit"):
                try:
                    consts = exe.mt5.get_trade_constants()
                    act = (
                        consts["ORDER_TYPE_BUY"]
                        if str(getattr(p, "direction", "BUY")).upper() == "BUY"
                        else consts["ORDER_TYPE_SELL"]
                    )
                    calc_p = exe.mt5.order_calc_profit(act, p.symbol, vol, entry, float(sl))
                    if isinstance(calc_p, (int, float)):
                        pos_risk = round(abs(float(calc_p)), 2)
                except Exception:
                    pos_risk = 0.0
            if pos_risk <= 0 and sl is not None and float(sl) > 0:
                si = exe.mt5.symbol_info(p.symbol) if exe.mt5 is not None else None
                ts = float(getattr(si, "trade_tick_size", 0.00001) or 0.00001) if si else 0.00001
                tv = float(getattr(si, "trade_tick_value", 1.0) or 1.0) if si else 1.0
                pos_risk = round((abs(entry - float(sl)) / max(ts, 1e-9)) * tv * vol, 2)
            risk_map[ticket] = pos_risk
            total_risk += pos_risk
            if per_trade_cap > 0 and pos_risk > per_trade_cap * 1.15:
                warnings.append(
                    f"CRITICAL RISK WARNING: #{ticket} {p.symbol} ({vol} lots) SL risk "
                    f"${pos_risk:.2f} exceeds {self.risk_profile.risk_per_trade_pct}% "
                    f"cap (${per_trade_cap:.2f})."
                )

        if max_open_cap > 0 and total_risk > max_open_cap * 1.05:
            warnings.append(
                f"CRITICAL RISK WARNING: Total open risk ${total_risk:.2f} exceeds "
                f"{self.risk_profile.max_open_risk_pct}% limit (${max_open_cap:.2f})."
            )
        self.critical_risk_warnings = warnings
        return round(total_risk, 2), risk_map, warnings

    async def _run_periodic_m21_learning(self) -> None:
        lrn = getattr(self.services, "learning", None)
        if lrn is None or getattr(lrn, "learning_paused", False):
            return
        try:
            lrn.evaluate_closed_trades()
            if getattr(lrn, "shadow_tracker", None) is not None and getattr(self.services, "chart_ta", None) is not None:
                await asyncio.to_thread(
                    lrn.shadow_tracker.evaluate_pending_with_candles,
                    self.services.chart_ta,
                    10,
                )
            if self.cycles_completed > 0 and self.cycles_completed % 10 == 0:
                lrn.check_drift()
        except Exception:
            pass

    async def _run_loop(self) -> None:
        while self.auto_enabled:
            try:
                self.cooldown_reason = None
                self.worker_heartbeat_utc = datetime.now(UTC).isoformat()
                t0 = datetime.now(UTC)
                await self.run_single_cycle(
                    allow_execution=(not self.paused and self.operating_mode == "AUTONOMOUS_DEMO")
                )
                self.last_cycle_duration_ms = round(
                    (datetime.now(UTC) - t0).total_seconds() * 1000.0, 1
                )
                self.worker_heartbeat_utc = datetime.now(UTC).isoformat()
                if not self.auto_enabled or self.state == FundManagerState.SAFETY_HALT:
                    break
                if self._close_triggered_immediate_scan and not self.paused:
                    self._close_triggered_immediate_scan = False
                    self.next_scan_utc = datetime.now(UTC).isoformat()
                    self._persist_state()
                    await asyncio.sleep(2)
                    continue
                self.state = FundManagerState.PAUSED if self.paused else FundManagerState.COOLDOWN
                wait_sec = self.risk_profile.scan_interval_sec
                self.cooldown_reason = (
                    "Autonomous mode paused by operator"
                    if self.paused
                    else f"Inter-scan interval ({self.last_cycle_outcome}; waiting {wait_sec}s for next scan)"
                )
                self.next_scan_utc = (datetime.now(UTC) + timedelta(seconds=wait_sec)).isoformat()
                self._persist_state()
                await asyncio.sleep(wait_sec)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.consecutive_errors += 1
                self._last_error = str(exc)
                self._record_decision("LOOP_ERROR", str(exc)[:180])
                if self.consecutive_errors >= 5:
                    self._trigger_safety_halt(
                        f"Worker halted after {self.consecutive_errors} errors: {str(exc)[:100]}"
                    )
                    break
                self.state = FundManagerState.ERROR
                backoff = min(60, 5 * (2 ** min(4, self.consecutive_errors - 1)))
                await asyncio.sleep(backoff)

    async def run_single_cycle(self, allow_execution: bool = True) -> dict[str, Any]:
        """Execute one full Fund Manager decision & position-management cycle."""
        async with self._cycle_lock:
            exe = self.services.execution
            if (
                exe.settings.execution_mode == ExecutionMode.MT5_LIVE
                or exe.settings.allow_live_execution
            ):
                self._trigger_safety_halt(
                    "LIVE mode detected; autonomous trading halted (DEMO only)."
                )
                return {"status": "SAFETY_HALT"}

            # 1. Connect & Verify MT5 DEMO
            self.state = FundManagerState.CONNECTING
            mt5_health = exe.mt5.health_check()
            if mt5_health.get("status") != "connected":
                self.consecutive_errors += 1
                self._record_decision(
                    "MT5_DISCONNECTED", "MT5 terminal disconnected; preserving protective stops."
                )
                if self.consecutive_errors >= 3:
                    self._trigger_safety_halt(
                        "MT5 terminal disconnected across 3 consecutive checks."
                    )
                    return {"status": "SAFETY_HALT"}
                self.state = FundManagerState.ERROR
                return {"status": "MT5_DISCONNECTED"}

            acct = mt5_health.get("account") or {}
            if str(acct.get("trade_mode", "")).upper() not in ("DEMO", "0", ""):
                self._trigger_safety_halt(
                    f"Non-DEMO MT5 account mode detected: {acct.get('trade_mode')}"
                )
                return {"status": "SAFETY_HALT"}

            self.consecutive_errors = 0
            risk_ov = exe.risk_engine.get_overview()
            if risk_ov.get("global_emergency_stop"):
                self._trigger_safety_halt("M18 Global Emergency Stop is active.")
                await self._manage_open_positions()
                return {"status": "SAFETY_HALT"}

            # 2. Reconcile with MT5 & detect closed trades
            self.state = FundManagerState.RECONCILING
            try:
                if hasattr(exe, "reconcile_once"):
                    rec_res = exe.reconcile_once()
                    if asyncio.iscoroutine(rec_res):
                        await rec_res
            except Exception as exc:
                self._trigger_safety_halt(f"Position reconciliation failed: {exc}")
                return {"status": "SAFETY_HALT"}

            curr_open_tickets = {
                int(p.position_ticket)
                for p in exe.positions.values()
                if getattr(p, "status", "") == "OPEN"
            }
            closed_tickets = self._known_open_tickets - curr_open_tickets
            if closed_tickets:
                self._close_triggered_immediate_scan = True
                self._record_decision(
                    "TRADE_CLOSED_RECONCILED",
                    f"Closed MT5 tickets reconciled ({sorted(closed_tickets)}); "
                    "next scan triggered.",
                )
            self._known_open_tickets = curr_open_tickets

            # 3. Position Monitoring & Risk Audit (regardless of new entries)
            self.state = FundManagerState.POSITION_MONITORING
            await self._manage_open_positions()
            total_open_risk, _, risk_warnings = self._audit_open_positions_risk(acct)
            if risk_warnings:
                for w in risk_warnings[:2]:
                    if not self.decisions or self.decisions[0].detail != w:
                        self._record_decision("CRITICAL_RISK_WARNING", w)

            # Authoritative Daily Profit/Loss & Drawdown Lock Check
            ledger = self._evaluate_authoritative_daily_ledger(acct, total_open_risk)
            if ledger is not None and str(ledger.lock_state) != "UNLOCKED":
                self._trigger_safety_halt(ledger.lock_reason or str(ledger.lock_state))
                ra = getattr(self.services, "risk_authority", None)
                if ra is not None:
                    if (
                        str(ledger.lock_state) == "DAILY_PROFIT_TARGET_REACHED"
                        and ra.config.on_profit_target_behavior == "STOP_AND_REQUEST_CLOSE_ALL"
                        and ra.config.confirm_auto_close_on_target
                    ) or (
                        str(ledger.lock_state) == "DAILY_LOSS_LIMIT_REACHED"
                        and ra.config.on_daily_loss_behavior == "STOP_AND_EMERGENCY_CLOSE"
                    ):
                        await self.close_all_positions(confirm=True)
                return {"status": ledger.lock_state.value, "reason": ledger.lock_reason}

            # Fallback daily drawdown safety halt check when risk_authority is absent
            perf_now = build_performance_report(
                self.services, PerformanceFilter(account_mode=exe.settings.execution_mode.value)
            )
            if (
                ledger is None
                and perf_now.current_drawdown_pct >= self.risk_profile.max_daily_drawdown_pct
            ):
                self._trigger_safety_halt(
                    f"Drawdown {perf_now.current_drawdown_pct:.2f}% >= limit "
                    f"{self.risk_profile.max_daily_drawdown_pct:.2f}%"
                )
                return {"status": "SAFETY_HALT"}

            # 4. Scan & Analyze Opportunities (always runs even when positions are open)
            self.state = FundManagerState.SCANNING
            opp_engine = getattr(self.services, "opportunities", None)
            if opp_engine is None:
                self.state = FundManagerState.ERROR
                return {"status": "OPPORTUNITIES_UNAVAILABLE"}

            self.state = FundManagerState.ANALYZING
            scan_tf = "H1" if (self.cycles_completed % 2 == 0) else "M15"
            self.current_timeframe = scan_tf
            self.current_symbol = "MULTI_MARKET"
            scan = await opp_engine.scan_all_markets(
                primary_timeframe=scan_tf, max_candidates=15, refresh_scanner=True
            )
            self.scans_completed += 1
            self.last_scan_utc = datetime.now(UTC).isoformat()
            self.last_cycle_scan_id = scan.scan_id
            if scan.best_opportunity is not None:
                self.current_symbol = scan.best_opportunity.symbol
                self.last_opportunity_utc = self.last_scan_utc
            self.state = FundManagerState.RANKING_OPPORTUNITIES

            try:
                from app.voice.speech_queue import SpeechPriority, record_task_event

                best_c = scan.best_opportunity
                best_txt = (
                    f"Best preliminary candidate {best_c.symbol} {best_c.direction} (score {best_c.score:.1f})."
                    if best_c is not None
                    else "Abhi koi qualifying setup nahi mila."
                )
                record_task_event(
                    task_id=f"fm-scan-{scan.scan_id}",
                    task_type="SCAN",
                    source_module="M02/HUNTER",
                    action_name=f"Auto Cycle #{self.cycles_completed + 1} Market Scan",
                    symbol=best_c.symbol if best_c else None,
                    timeframe="M15",
                    stage="COMPLETED",
                    status="COMPLETED",
                    result_summary=(
                        f"Scanned {scan.total_scanned}/{scan.total_discovered} instruments: "
                        f"{scan.eligible_count} eligible, {scan.rejected_count} rejected."
                    ),
                    speak_text=(
                        f"Cycle {self.cycles_completed + 1} scanning complete. "
                        f"{scan.total_scanned} instruments scan hue, {scan.eligible_count} eligible aur {scan.rejected_count} rejected hain. {best_txt}"
                    ),
                    speak_text_en=(
                        f"Cycle {self.cycles_completed + 1} scan complete: {scan.total_scanned} of {scan.total_discovered} scanned, "
                        f"{scan.eligible_count} eligible, {scan.rejected_count} rejected."
                    ),
                    priority=SpeechPriority.NORMAL,
                    cooldown_sec=4.0,
                )
            except Exception:
                pass

            executed_orders: list[dict[str, Any]] = []
            candidates = list(scan.ranked_opportunities or [])

            if not candidates:
                self.state = (
                    FundManagerState.PAUSED
                    if self.paused
                    else FundManagerState.WAITING_FOR_ELIGIBILITY
                )
                self.last_cycle_outcome = "NO_QUALIFYING_SETUP"
                self.current_pipeline_blocker = "NO_QUALIFYING_SETUP (0 ranked candidates from scanner/markets closed)"
                self.last_cycle_stage = self.state.value
                self.cycles_completed += 1
                self.wait_signals += 1
                self._persist_state()
                return {
                    "status": "NO_TRADE",
                    "outcome": self.last_cycle_outcome,
                    "scan_id": scan.scan_id,
                    "executed": [],
                }

            if risk_warnings:
                self.state = FundManagerState.POSITION_MONITORING
                self.last_cycle_outcome = "RISK_BLOCKED"
                self.last_cycle_stage = self.state.value
                self.cycles_completed += 1
                self.wait_signals += 1
                self._persist_state()
                return {
                    "status": "RISK_WARNING_BLOCKED_NEW_ENTRY",
                    "outcome": self.last_cycle_outcome,
                    "reason": risk_warnings[0],
                    "executed": [],
                }

            # 5. Evaluate ranked candidates in order until an eligible trade executes
            last_rej_reason = "No ranked candidate satisfied eligibility gates."
            for cand in candidates:
                self.state = FundManagerState.SELECTING_STRATEGIES
                sig_rec = InternalSignalRecord(
                    signal_id=f"sig_{uuid.uuid4().hex[:10]}",
                    provider_strategy=cand.selected_strategy,
                    symbol=cand.symbol,
                    category=cand.category,
                    direction=cand.direction,
                    entry_price=cand.entry_price or 0.0,
                    stop_loss=cand.stop_loss or 0.0,
                    take_profit_1=cand.take_profit_1 or 0.0,
                    suggested_volume=cand.position_size_lots or 0.01,
                    risk_amount_currency=cand.risk_amount_currency or 0.0,
                    timeframe=cand.timeframe,
                    expires_at_utc=(datetime.now(UTC) + timedelta(minutes=15)).isoformat(),
                    invalidation_price=cand.invalidation_price,
                    analysis_summary=(
                        f"Score={cand.score}, Regime={cand.regime}, "
                        f"MTF={cand.mtf_consensus.get('alignment')}"
                    ),
                )
                self.signals_generated += 1

                self.state = FundManagerState.CALCULATING_RISK
                if cand.score < self.risk_profile.min_opportunity_score:
                    sig_rec.consumer_status = "REJECTED"
                    sig_rec.consumer_reason = (
                        f"Score {cand.score} < min {self.risk_profile.min_opportunity_score}"
                    )
                elif (cand.risk_reward or 0.0) < self.risk_profile.min_rr_ratio:
                    sig_rec.consumer_status = "REJECTED"
                    sig_rec.consumer_reason = (
                        f"R:R {cand.risk_reward} < min {self.risk_profile.min_rr_ratio}"
                    )
                elif cand.selected_strategy in self.allocator.disabled_overrides:
                    sig_rec.consumer_status = "REJECTED"
                    sig_rec.consumer_reason = (
                        f"Strategy {cand.selected_strategy} disabled by Fund Manager"
                    )
                elif (
                    getattr(self.services, "strategy_validation_gate", None) is not None
                    and not self.services.strategy_validation_gate.is_demo_eligible(
                        cand.selected_strategy
                    )[0]
                ):
                    sig_rec.consumer_status = "REJECTED"
                    sig_rec.consumer_reason = (
                        self.services.strategy_validation_gate.is_demo_eligible(
                            cand.selected_strategy
                        )[1]
                    )
                elif (
                    getattr(self.services, "quant_research", None) is not None
                    and self.services.quant_research.is_strategy_suspended(cand.selected_strategy)[
                        0
                    ]
                ):
                    sig_rec.consumer_status = "REJECTED"
                    sig_rec.consumer_reason = (
                        f"Strategy {cand.selected_strategy} suspended by Drift Detection: "
                        f"{self.services.quant_research.is_strategy_suspended(cand.selected_strategy)[1]}"
                    )
                else:
                    qr = getattr(self.services, "quant_research", None)
                    if qr is not None:
                        cost_ok, cost_msg = qr.check_execution_cost_edge(
                            cand.symbol,
                            cand.spread_points,
                            float(cand.reward_tp1 or 0.0),
                            float(cand.risk_amount_currency or 0.0),
                        )
                        if not cost_ok:
                            sig_rec.consumer_status = "REJECTED"
                            sig_rec.consumer_reason = cost_msg
                    qi = getattr(cand, "quant_intelligence", None) or {}
                    if sig_rec.consumer_status != "REJECTED" and isinstance(qi, dict) and qi:
                        if qi.get("data_valid") is False:
                            sig_rec.consumer_status = "REJECTED"
                            sig_rec.consumer_reason = f"Quant Data Gate failed: {qi.get('issues', [])}"
                        elif qi.get("regime_compatible") is False:
                            sig_rec.consumer_status = "REJECTED"
                            sig_rec.consumer_reason = f"Regime gate blocked: {qi.get('regime_note', qi.get('regime'))}"
                        elif qi.get("meta_decision") == "REJECT":
                            sig_rec.consumer_status = "REJECTED"
                            sig_rec.consumer_reason = f"Meta-Label REJECT: {qi.get('meta_reason', 'negative expected net value')}"
                        elif qi.get("meta_decision") == "ABSTAIN":
                            sig_rec.consumer_status = "REJECTED"
                            sig_rec.consumer_reason = (
                                f"Meta-Label ABSTAIN ({qi.get('calibration_status', 'UNCALIBRATED')}, "
                                f"ENV={qi.get('expected_net_value_r', '--')}R): {qi.get('meta_reason', '')}"
                            )
                    opp_eng = getattr(self.services, "opportunities", None)
                    if sig_rec.consumer_status != "REJECTED" and opp_eng is not None and getattr(opp_eng, "hunter_config", None) is not None and opp_eng.hunter_config.hunter_enabled:
                        from app.opportunities.hunter import evaluate_80pct_gate
                        gate_res = evaluate_80pct_gate(cand.model_dump(mode="json"), opp_eng.hunter_config)
                        if not gate_res.passed:
                            sig_rec.consumer_status = "REJECTED"
                            sig_rec.consumer_reason = f"80% Hunter Gate blocked: {'; '.join(gate_res.gate_failures)}"
                    if sig_rec.consumer_status != "REJECTED":
                        last_sym_ts = self.last_trade_by_symbol.get(cand.symbol)
                        if last_sym_ts and (datetime.now(UTC) - last_sym_ts) < timedelta(
                            minutes=self.risk_profile.cooldown_minutes
                        ):
                            sig_rec.consumer_status = "REJECTED"
                            sig_rec.consumer_reason = (
                                f"Symbol cooldown active ({self.risk_profile.cooldown_minutes}m)"
                            )
                        else:
                            eq = float(acct.get("equity", 0.0) or 0.0)
                            fm = float(acct.get("margin_free", 0.0) or 0.0)
                            ok_alloc, alloc_msg = self.allocator.check_correlation_and_budget(
                                symbol=cand.symbol,
                                open_positions=list(exe.positions.values()),
                                equity=eq,
                                free_margin=fm,
                                profile=self.risk_profile,
                                proposed_risk_usd=float(cand.risk_amount_currency or 0.0),
                            )
                            if not ok_alloc:
                                sig_rec.consumer_status = "REJECTED"
                                sig_rec.consumer_reason = alloc_msg

                if sig_rec.consumer_status == "REJECTED":
                    last_rej_reason = sig_rec.consumer_reason
                    self.signals_rejected += 1
                    self.internal_signals.insert(0, sig_rec)
                    self.internal_signals = self.internal_signals[:80]
                    self._persist_signal(sig_rec)
                    self._record_decision(
                        "SIGNAL_REJECTED",
                        sig_rec.consumer_reason,
                        cand.symbol,
                        cand.selected_strategy,
                    )
                    continue

                # 6. M18 Risk Firewall & M19 DEMO Execution
                self.state = FundManagerState.RISK_VALIDATION
                tick = exe.mt5.symbol_info_tick(cand.symbol)
                raw_ts = tick.get("time_utc") if isinstance(tick, dict) else None
                q_ts = (
                    raw_ts.isoformat()
                    if hasattr(raw_ts, "isoformat")
                    else (str(raw_ts) if raw_ts else None)
                )
                req = RiskValidationRequest(
                    trade_intent_id=sig_rec.signal_id,
                    symbol=cand.symbol,
                    asset_class=cand.category,
                    timeframe=cand.timeframe,
                    direction=cand.direction,
                    entry_price=cand.entry_price or 0.0,
                    stop_loss=cand.stop_loss or 0.0,
                    take_profit=cand.take_profit_1 or 0.0,
                    strategy_id=cand.selected_strategy,
                    account_context=exe.settings.execution_mode.value,
                    bid=float(tick.get("bid"))
                    if isinstance(tick, dict) and tick.get("bid")
                    else None,
                    ask=float(tick.get("ask"))
                    if isinstance(tick, dict) and tick.get("ask")
                    else None,
                    quote_timestamp_utc=q_ts,
                    max_risk_pct_override=self.risk_profile.risk_per_trade_pct,
                )
                self.orders_requested += 1
                decision = exe.risk_engine.validate_trade_intent(req)
                if not decision.approved or decision.approved_order is None:
                    rej_obj = getattr(decision, "rejection", None)
                    rej_r = (
                        [f"{getattr(rej_obj, 'blocking_rule_id', 'M18')}: {rej_obj.reason}"]
                        if getattr(rej_obj, "reason", None)
                        else list(getattr(rej_obj, "reasons", None) or ["M18 rejected"])
                    )
                    sig_rec.consumer_status = "REJECTED"
                    sig_rec.consumer_reason = "; ".join(rej_r)
                    last_rej_reason = sig_rec.consumer_reason
                    self.signals_rejected += 1
                    self.orders_rejected += 1
                    self.internal_signals.insert(0, sig_rec)
                    self._persist_signal(sig_rec)
                    self._record_decision(
                        "M18_REJECTED",
                        sig_rec.consumer_reason,
                        cand.symbol,
                        cand.selected_strategy,
                    )
                    continue

                if not allow_execution or self.paused:
                    sig_rec.consumer_status = "VALIDATED"
                    sig_rec.consumer_reason = f"Qualified for {self.operating_mode}; auto-execution disabled."
                    self.internal_signals.insert(0, sig_rec)
                    self._persist_signal(sig_rec)
                    self._record_decision(
                        "READY_FOR_DEMO",
                        f"{cand.direction} {cand.symbol} passed 80% Hunter & M18 ({self.operating_mode})",
                        cand.symbol,
                        cand.selected_strategy,
                    )
                    continue

                self.state = FundManagerState.EXECUTING
                order = await exe.execute_by_approval_id(decision.approved_order.approval_id)
                self.state = FundManagerState.VERIFYING_EXECUTION
                order_status = getattr(
                    getattr(order, "status", None), "value", str(getattr(order, "status", ""))
                )
                if order_status in ("FILLED", "PARTIAL_FILL"):
                    sig_rec.consumer_status = "EXECUTED"
                    sig_rec.broker_order_ticket = getattr(order, "broker_order_ticket", None)
                    sig_rec.position_ticket = getattr(order, "position_ticket", None)
                    self.orders_accepted += 1
                    self.last_successful_trade_utc = datetime.now(UTC).isoformat()
                    self.last_trade_by_symbol[cand.symbol] = datetime.now(UTC)
                    executed_orders.append(order.model_dump(mode="json"))
                    lrn = getattr(self.services, "learning", None)
                    if lrn is not None and hasattr(lrn, "capture_entry_snapshot"):
                        lrn.capture_entry_snapshot(
                            position_ticket=int(sig_rec.position_ticket) if sig_rec.position_ticket else None,
                            symbol=cand.symbol,
                            strategy_id=cand.selected_strategy,
                            snapshot={
                                "regime": cand.regime,
                                "spread_points": cand.spread_points,
                                "risk_reward": cand.risk_reward,
                                "trend_direction": cand.trend_direction,
                                "ta_confirmation": cand.ta_confirmation,
                                "pa_confirmation": cand.pa_confirmation,
                                "smc_confirmation": cand.smc_confirmation,
                                "order_flow_confirmation": cand.order_flow_confirmation,
                                "ai_specialists_summary": cand.ai_specialists_summary,
                                "quant_intelligence": cand.quant_intelligence,
                                "chart_intelligence_snapshot": cand.chart_intelligence_snapshot,
                            },
                        )
                    self._record_decision(
                        "EXECUTED_DEMO",
                        f"{cand.direction} {cand.symbol} @ {order.actual_fill_price} "
                        f"(ticket={sig_rec.broker_order_ticket})",
                        cand.symbol,
                        cand.selected_strategy,
                    )
                    try:
                        from app.voice.speech_queue import SpeechPriority, record_task_event

                        record_task_event(
                            task_id=f"fm-exec-{sig_rec.broker_order_ticket or uuid.uuid4().hex[:6]}",
                            task_type="EXECUTION",
                            source_module="M19",
                            action_name=f"Executed {cand.direction} {cand.symbol}",
                            symbol=cand.symbol,
                            timeframe=cand.timeframe,
                            ticket=int(sig_rec.broker_order_ticket) if sig_rec.broker_order_ticket else None,
                            stage="COMPLETED",
                            status="COMPLETED",
                            result_summary=(
                                f"MT5 DEMO {cand.direction} {cand.symbol} @ {order.actual_fill_price}, "
                                f"SL={decision.approved_order.stop_loss}, TP={decision.approved_order.take_profit}, "
                                f"Vol={decision.approved_order.approved_volume} lots, Risk=${decision.approved_order.monetary_risk_amount:.2f}."
                            ),
                            speak_text=(
                                f"Nayi {cand.symbol} {cand.direction} DEMO trade execute ho gayi hai. "
                                f"Entry {order.actual_fill_price}, Stop Loss {decision.approved_order.stop_loss}, "
                                f"Take Profit {decision.approved_order.take_profit}, volume {decision.approved_order.approved_volume} lots."
                            ),
                            speak_text_en=(
                                f"New {cand.symbol} {cand.direction} DEMO trade executed at {order.actual_fill_price}, "
                                f"SL {decision.approved_order.stop_loss}, TP {decision.approved_order.take_profit}."
                            ),
                            priority=SpeechPriority.HIGH,
                            cooldown_sec=1.0,
                        )
                    except Exception:
                        pass
                    self.internal_signals.insert(0, sig_rec)
                    self._persist_signal(sig_rec)
                    break
                else:
                    sig_rec.consumer_status = "REJECTED"
                    sig_rec.consumer_reason = str(
                        getattr(order, "broker_comment", "Execution rejected")
                    )
                    last_rej_reason = sig_rec.consumer_reason
                    self.orders_rejected += 1
                    self._record_decision(
                        "EXEC_FAILED",
                        sig_rec.consumer_reason,
                        cand.symbol,
                        cand.selected_strategy,
                    )
                    try:
                        from app.voice.speech_queue import SpeechPriority, record_task_event

                        record_task_event(
                            task_id=f"fm-execfail-{cand.symbol}-{uuid.uuid4().hex[:6]}",
                            task_type="EXECUTION",
                            source_module="M19",
                            action_name=f"Execution Rejected {cand.symbol}",
                            symbol=cand.symbol,
                            timeframe=cand.timeframe,
                            stage="FAILED",
                            status="FAILED",
                            result_summary=sig_rec.consumer_reason,
                            error_reason=sig_rec.consumer_reason,
                            speak_text=f"Trade execute nahi ho saki. {cand.symbol} order broker ne reject kiya: {sig_rec.consumer_reason}.",
                            speak_text_en=f"Order execution rejected for {cand.symbol}: {sig_rec.consumer_reason}.",
                            priority=SpeechPriority.CRITICAL,
                            cooldown_sec=5.0,
                        )
                    except Exception:
                        pass
                    self.internal_signals.insert(0, sig_rec)
                    self._persist_signal(sig_rec)

            if not executed_orders:
                self.state = (
                    FundManagerState.PAUSED if self.paused else FundManagerState.WAITING_FOR_ELIGIBILITY
                )
                self.last_cycle_outcome = (
                    "ABSTAINED"
                    if "ABSTAIN" in last_rej_reason.upper() or "UNCALIBRATED" in last_rej_reason.upper()
                    else "NO_QUALIFYING_SETUP"
                )
                self.last_cycle_stage = self.state.value
                self.cycles_completed += 1
                self.wait_signals += 1
                self._persist_state()
                try:
                    from app.voice.speech_queue import SpeechPriority, record_task_event

                    wait_phrases = [
                        f"Abhi koi validated 80 percent opportunity nahi mili hai ({last_rej_reason}). Main next scanning cycle continue kar rahi hoon.",
                        f"Probability calibration ya risk validation abhi strict 80 percent gate pass nahi kar rahi ({last_rej_reason}). Main wait kar rahi hoon.",
                        "Filhaal koi qualifying trade nahi mili. Main next market scanner batch ke liye ready hoon.",
                    ]
                    chosen_hi = wait_phrases[self.cycles_completed % len(wait_phrases)]
                    record_task_event(
                        task_id=f"fm-wait-{scan.scan_id}",
                        task_type="OPPORTUNITY_HUNTER",
                        source_module="HUNTER",
                        action_name=f"Cycle #{self.cycles_completed} Eligibility Check",
                        stage="REJECTED",
                        status="REJECTED",
                        result_summary=f"{self.last_cycle_outcome}: {last_rej_reason}",
                        speak_text=chosen_hi,
                        speak_text_en=f"Cycle {self.cycles_completed} completed with no qualifying 80% setup: {last_rej_reason}.",
                        priority=SpeechPriority.NORMAL,
                        cooldown_sec=12.0,
                    )
                except Exception:
                    pass
                await self._run_periodic_m21_learning()
                return {
                    "status": "SIGNAL_REJECTED" if allow_execution else "MONITORED_ONLY",
                    "outcome": self.last_cycle_outcome,
                    "scan_id": scan.scan_id,
                    "reason": last_rej_reason,
                    "executed": [],
                }

            self.state = FundManagerState.PERFORMANCE_EVALUATION
            await self._run_periodic_m21_learning()
            self.last_cycle_outcome = "EXECUTED"
            self.last_cycle_stage = self.state.value
            self.cycles_completed += 1
            self._persist_state()
            return {
                "status": "COMPLETED",
                "outcome": self.last_cycle_outcome,
                "scan_id": scan.scan_id,
                "executed": executed_orders,
            }

    async def _manage_open_positions(self) -> None:
        """Module 6: Continuous position management (max-hold exit & BE/trailing check)."""
        exe = self.services.execution
        now = datetime.now(UTC)
        max_hold = timedelta(minutes=self.risk_profile.max_hold_minutes)
        for p in list(exe.positions.values()):
            if getattr(p, "status", "") != "OPEN":
                continue
            opened = getattr(p, "opened_at_utc", None)
            if isinstance(opened, str):
                try:
                    opened = datetime.fromisoformat(opened.replace("Z", "+00:00"))
                except Exception:
                    opened = None
            if opened and (now - opened) > max_hold:
                try:
                    ok, msg = exe.pos_manager.close_position(p, reason="MAX_HOLD_DURATION_EXIT")
                    self.trade_mgmt_actions.insert(
                        0,
                        {
                            "timestamp_utc": now.isoformat(),
                            "ticket": p.position_ticket,
                            "symbol": p.symbol,
                            "action": "MAX_HOLD_EXIT",
                            "success": ok,
                            "detail": msg,
                        },
                    )
                    self.trade_mgmt_actions = self.trade_mgmt_actions[:50]
                except Exception:
                    pass

    def get_live_readiness(self) -> LiveReadinessReport:
        exe = self.services.execution
        mt5_h = exe.mt5.health_check()
        acct = mt5_h.get("account") or {}
        risk_ov = exe.risk_engine.get_overview()
        perf = build_performance_report(self.services, PerformanceFilter(account_mode="MT5_DEMO"))

        checks = [
            LiveReadinessCheckItem(
                id="mode_gate",
                label="Explicit LIVE mode disabled by default",
                passed=not exe.settings.allow_live_execution,
                detail=(
                    f"allow_live={exe.settings.allow_live_execution}, "
                    f"mode={exe.settings.execution_mode.value}"
                ),
            ),
            LiveReadinessCheckItem(
                id="mt5_conn",
                label="Verified MT5 broker connection",
                passed=mt5_h.get("status") == "connected",
                detail=f"status={mt5_h.get('status')}",
            ),
            LiveReadinessCheckItem(
                id="acct_id",
                label="Verified account identity & currency",
                passed=bool(acct.get("login")) and bool(acct.get("currency")),
                detail=f"server={acct.get('server')}, currency={acct.get('currency')}",
            ),
            LiveReadinessCheckItem(
                id="risk_limits",
                label="Active M18 daily & overall risk limits",
                passed=bool(risk_ov.get("rules_count", 25) >= 25),
                detail=(
                    f"rules={risk_ov.get('rules_count', 25)}, "
                    f"kill={risk_ov.get('global_emergency_stop')}"
                ),
            ),
            LiveReadinessCheckItem(
                id="demo_sample",
                label="Sustained DEMO validation sample (>=30 closed trades)",
                passed=perf.total_trades >= 30,
                detail=f"closed_demo_trades={perf.total_trades}/30",
            ),
        ]
        blockers = [c.label for c in checks if not c.passed and c.id != "mode_gate"]
        if not exe.settings.allow_live_execution:
            blockers.insert(0, "LIVE mode is locked off for safety (MT5_DEMO only).")
        return LiveReadinessReport(
            live_enabled=bool(exe.settings.allow_live_execution),
            ready_for_live=False,  # Requires explicit manual unlock + all checks
            account_mode=exe.settings.execution_mode.value,
            checks=checks,
            blocking_reasons=blockers,
        )

    def get_overview(self) -> FundManagerOverview:
        exe = self.services.execution
        mt5_h = exe.mt5.health_check()
        acct = mt5_h.get("account") or {}
        bal = float(acct.get("balance", 0.0) or 0.0)
        eq = float(acct.get("equity", bal) or bal)
        fm = float(acct.get("margin_free", 0.0) or 0.0)
        um = float(acct.get("margin", 0.0) or 0.0)
        curr = str(acct.get("currency", "USD") or "USD")

        open_pos = [
            p.model_dump(mode="json")
            for p in exe.positions.values()
            if getattr(p, "status", "") == "OPEN"
        ]
        perf = build_performance_report(
            self.services, PerformanceFilter(account_mode=exe.settings.execution_mode.value)
        )
        today_str = datetime.now(UTC).date().isoformat()
        today_pnl = sum(d["pnl"] for d in perf.daily_pnl if d["date"] == today_str)

        opp_engine = getattr(self.services, "opportunities", None)
        latest_scan = getattr(opp_engine, "latest_scan", None) if opp_engine else None
        best_dict = (
            latest_scan.best_opportunity.model_dump(mode="json")
            if latest_scan and latest_scan.best_opportunity
            else None
        )
        cur_regime = best_dict.get("regime", "UNKNOWN") if best_dict else "UNKNOWN"

        reg = getattr(getattr(self.services, "strategies", None), "registry", None)
        total_strats = len(reg.list_strategies(enabled_only=True)) if reg else 0
        active_strats = max(0, total_strats - len(self.allocator.disabled_overrides))

        port_risk, risk_map, risk_warnings = self._audit_open_positions_risk(acct)
        for p_dict in open_pos:
            tkt = int(p_dict.get("position_ticket", 0) or 0)
            p_dict["calculated_sl_risk_usd"] = risk_map.get(tkt, 0.0)

        sorted_orders = sorted(
            exe.orders.values(),
            key=lambda o: str(getattr(o, "created_at_utc", "")),
            reverse=True,
        )
        recent_execs = [o.model_dump(mode="json") for o in sorted_orders[:15]]
        raw_trades = getattr(exe, "trades", []) or []
        iter_trades = raw_trades.values() if isinstance(raw_trades, dict) else raw_trades
        closed_trades = sorted(
            [
                t.model_dump(mode="json") if hasattr(t, "model_dump") else dict(t)
                for t in iter_trades
            ],
            key=lambda td: str(td.get("closed_at_utc", "")),
        )
        last_closed = closed_trades[-1] if closed_trades else None
        ledger = self._evaluate_authoritative_daily_ledger(acct, port_risk)
        ra = getattr(self.services, "risk_authority", None)
        scanner_ov = None
        if getattr(self.services, "scanner", None) is not None:
            try:
                scanner_ov = self.services.scanner.get_overview()
            except Exception:
                scanner_ov = None
        val_gate = getattr(self.services, "strategy_validation_gate", None)
        validated_strats_cnt = len(val_gate.validated_strategy_ids()) if val_gate is not None else 0

        return FundManagerOverview(
            state=self.state,
            auto_enabled=self.auto_enabled,
            paused=self.paused,
            account_mode=exe.settings.execution_mode.value,
            live_enabled=bool(exe.settings.allow_live_execution),
            balance=round(bal, 2),
            equity=round(eq, 2),
            free_margin=round(fm, 2),
            used_margin=round(um, 2),
            currency=curr,
            realized_pnl=perf.net_profit,
            unrealized_pnl=round(eq - bal, 2),
            today_pnl=round(today_pnl, 2),
            overall_return_pct=perf.net_return_pct,
            current_drawdown_pct=perf.current_drawdown_pct,
            open_positions_count=len(open_pos),
            active_strategies_count=active_strats,
            current_portfolio_risk_usd=round(port_risk, 2),
            current_regime=cur_regime,
            last_scan_utc=self.last_scan_utc,
            last_successful_trade_utc=self.last_successful_trade_utc,
            next_scan_utc=self.next_scan_utc,
            cycles_completed=self.cycles_completed,
            scans_completed=self.scans_completed,
            signals_generated=self.signals_generated,
            signals_rejected=self.signals_rejected,
            orders_requested=self.orders_requested,
            orders_accepted=self.orders_accepted,
            orders_rejected=self.orders_rejected,
            risk_profile=self.risk_profile,
            best_opportunity=best_dict,
            open_positions=open_pos[:30],
            recent_executions=recent_execs,
            recent_decisions=self.decisions[:30],
            trade_management_actions=self.trade_mgmt_actions[:30],
            diagnostics={
                "mt5_status": mt5_h.get("status", "unknown"),
                "operating_mode": self.operating_mode,
                "last_cycle_outcome": self.last_cycle_outcome,
                "last_cycle_scan_id": self.last_cycle_scan_id,
                "last_cycle_stage": self.last_cycle_stage,
                "hunter_enabled": bool(
                    getattr(getattr(getattr(self.services, "opportunities", None), "hunter_config", None), "hunter_enabled", False)
                ),
                "worker_active": bool(
                    self.auto_enabled and self._loop_task is not None and not self._loop_task.done()
                ),
                "worker_heartbeat_utc": self.worker_heartbeat_utc,
                "last_cycle_duration_ms": self.last_cycle_duration_ms,
                "last_opportunity_utc": self.last_opportunity_utc,
                "available_position_capacity": max(
                    0, self.risk_profile.max_open_positions - len(open_pos)
                ),
                "symbols_discovered": getattr(latest_scan, "total_discovered", 0)
                if latest_scan
                else (getattr(scanner_ov, "total_discovered", 0) if scanner_ov else 0),
                "symbols_scanned": getattr(latest_scan, "total_scanned", 0)
                if latest_scan
                else (getattr(scanner_ov, "total_scanned", 0) if scanner_ov else 0),
                "active_forex": getattr(scanner_ov, "active_forex", 0) if scanner_ov else 0,
                "active_crypto": getattr(scanner_ov, "active_crypto", 0) if scanner_ov else 0,
                "validated_strategies_count": validated_strats_cnt,
                "eligible_opportunities_count": (
                    getattr(latest_scan, "eligible_count", 0) if latest_scan else 0
                ),
                "rejected_opportunities_count": (
                    getattr(latest_scan, "rejected_count", 0) if latest_scan else 0
                ),
                "last_executed_order": recent_execs[0] if recent_execs else None,
                "last_closed_trade": last_closed,
                "critical_risk_warnings": risk_warnings,
                "safety_halt_reason": self.safety_halt_reason,
                "last_error": self._last_error,
                "config_version": ra.config.config_version if ra is not None else 1,
                "daily_ledger": ledger.model_dump(mode="json") if ledger is not None else None,
                "local_pc_limitation": (
                    "Runs locally; pauses if PC sleeps, shuts down, or MT5 closes."
                ),
            },
        )

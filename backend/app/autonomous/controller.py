"""Full Autonomous Mode Master Controller — Coordinates M01-M24, FundManager, Hunter, News & Learning."""

from __future__ import annotations

import asyncio
import inspect
import json
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from loguru import logger


class MasterControllerState(StrEnum):
    STOPPED = "STOPPED"
    STARTING = "STARTING"
    INITIALIZING = "INITIALIZING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    RECOVERING = "RECOVERING"
    DEGRADED = "DEGRADED"
    ERROR = "ERROR"
    EMERGENCY_STOP = "EMERGENCY_STOP"


class AutonomousMasterController:
    """Single-instance Master Orchestrator coordinating all M01-M24 engines in MT5_DEMO mode."""

    def __init__(self, services: Any) -> None:
        self.services = services
        self.state: MasterControllerState = MasterControllerState.STOPPED
        self.session_id: str | None = None
        self.session_started_utc: str | None = None
        self.last_health_check_utc: str | None = None
        self.last_heartbeat_utc: str | None = None
        self.last_news_sync_utc: str | None = None
        self.last_error: str | None = None
        self.recovery_count: int = 0
        self.restart_count: int = 0
        self._lock = asyncio.Lock()
        self._supervisor_task: asyncio.Task[None] | None = None
        self._running: bool = False
        self._ensure_tables()

    def _ensure_tables(self) -> None:
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return
        try:
            with sqlite.transaction() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS autonomous_sessions (
                        session_id TEXT PRIMARY KEY,
                        state TEXT NOT NULL,
                        operating_mode TEXT NOT NULL,
                        started_at_utc TEXT NOT NULL,
                        ended_at_utc TEXT,
                        recovery_count INTEGER NOT NULL DEFAULT 0,
                        last_error TEXT,
                        payload_json TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS autonomous_events (
                        event_id TEXT PRIMARY KEY,
                        session_id TEXT,
                        event_type TEXT NOT NULL,
                        severity TEXT NOT NULL,
                        message TEXT NOT NULL,
                        timestamp_utc TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    """
                )
        except Exception as exc:
            logger.warning("Autonomous SQLite table setup warning: {}", exc)

    def _record_event(
        self,
        event_type: str,
        message: str,
        *,
        severity: str = "INFO",
        details: dict[str, Any] | None = None,
    ) -> None:
        now_iso = datetime.now(UTC).isoformat()
        ev_id = f"autoev_{uuid.uuid4().hex[:10]}"
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is not None:
            try:
                with sqlite.transaction() as conn:
                    conn.execute(
                        """
                        INSERT INTO autonomous_events (
                            event_id, session_id, event_type, severity, message, timestamp_utc, payload_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            ev_id,
                            self.session_id,
                            event_type,
                            severity,
                            message,
                            now_iso,
                            json.dumps(details or {}, default=str),
                        ),
                    )
            except Exception:
                pass
        audit = getattr(self.services, "audit", None)
        if audit is not None:
            try:
                audit.record(
                    category="AUTONOMOUS_MASTER",
                    event_type=event_type,
                    message=message,
                    level=severity,
                    details=details or {},
                )
            except Exception:
                pass
        if event_type in (
            "AUTONOMOUS_START_REQUESTED",
            "AUTONOMOUS_STARTED",
            "AUTONOMOUS_PAUSED",
            "AUTONOMOUS_RESUMED",
            "AUTONOMOUS_STOPPED",
            "EMERGENCY_STOP",
            "PREFLIGHT_FAILED",
            "START_FAILED",
            "MT5_DISCONNECTED",
            "MT5_RECOVERED",
            "WORKER_RECOVERED",
        ):
            try:
                from app.voice.speech_queue import SpeechPriority, record_task_event

                is_crit = severity in ("CRITICAL", "ERROR")
                prio = SpeechPriority.CRITICAL if is_crit else SpeechPriority.HIGH
                st = "FAILED" if severity in ("ERROR", "CRITICAL") and "FAILED" in event_type else "COMPLETED"
                record_task_event(
                    task_id=f"auto-{ev_id}",
                    task_type="AUTONOMOUS_MASTER",
                    source_module="AUTONOMOUS",
                    action_name=event_type.replace("_", " ").title(),
                    stage=st,
                    status=st,
                    result_summary=message,
                    speak_text=message,
                    speak_text_en=message,
                    priority=prio,
                    cooldown_sec=2.0,
                )
            except Exception:
                pass

    def _persist_session(self, ended: bool = False) -> None:
        if not self.session_id:
            return
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return
        now_iso = datetime.now(UTC).isoformat()
        try:
            with sqlite.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO autonomous_sessions (
                        session_id, state, operating_mode, started_at_utc, ended_at_utc,
                        recovery_count, last_error, payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        state = excluded.state,
                        ended_at_utc = excluded.ended_at_utc,
                        recovery_count = excluded.recovery_count,
                        last_error = excluded.last_error,
                        payload_json = excluded.payload_json;
                    """,
                    (
                        self.session_id,
                        self.state.value,
                        "MT5_DEMO",
                        self.session_started_utc or now_iso,
                        now_iso if ended else None,
                        self.recovery_count,
                        self.last_error,
                        json.dumps({"state": self.state.value, "recovery_count": self.recovery_count}),
                    ),
                )
        except Exception:
            pass

    def run_preflight(self) -> dict[str, Any]:
        """Verify all critical dependencies before activating autonomous DEMO trading."""
        checks: dict[str, Any] = {}
        blockers: list[str] = []

        # 1. SQLite
        sqlite = getattr(self.services, "sqlite", None)
        sqlite_ok = sqlite is not None
        checks["sqlite"] = "READY" if sqlite_ok else "UNAVAILABLE"
        if not sqlite_ok:
            blockers.append("SQLite persistence store unavailable")

        # 2. MT5 & DEMO safety
        mt5 = getattr(self.services, "mt5", None)
        mt5_h = mt5.health_check() if mt5 is not None else {"status": "unavailable"}
        mt5_ok = mt5_h.get("status") == "connected"
        checks["mt5"] = mt5_h.get("status", "unavailable")
        if not mt5_ok:
            blockers.append("MetaTrader 5 terminal is not connected")

        # 3. M18 Risk & M19 Execution (LIVE must be disabled)
        exe = getattr(self.services, "execution", None)
        if exe is None:
            checks["execution"] = "UNAVAILABLE"
            blockers.append("M19 MT5ExecutionEngine unavailable")
        else:
            mode_val = getattr(getattr(exe.settings, "execution_mode", None), "value", str(exe.settings.execution_mode))
            live_flag = bool(getattr(exe.settings, "allow_live_execution", False))
            checks["execution"] = mode_val
            checks["mt5_live_disabled"] = not live_flag and mode_val != "MT5_LIVE"
            if live_flag or mode_val == "MT5_LIVE":
                blockers.append("MT5_LIVE must remain disabled for autonomous mode")

            risk_ov = exe.risk_engine.get_overview() if getattr(exe, "risk_engine", None) else {}
            checks["m18_emergency_stop"] = bool(risk_ov.get("global_emergency_stop", False))
            if checks["m18_emergency_stop"]:
                blockers.append("M18 Global Emergency Stop is active")

        # 4. Scanner, Strategies, Opportunities, Learning, News
        checks["scanner"] = "READY" if getattr(self.services, "scanner", None) is not None else "UNAVAILABLE"
        strat_reg = getattr(getattr(self.services, "strategies", None), "registry", None)
        if strat_reg is not None and hasattr(strat_reg, "list_strategies"):
            checks["strategies"] = len(strat_reg.list_strategies())
        elif strat_reg is not None and hasattr(strat_reg, "all_strategies"):
            checks["strategies"] = len(strat_reg.all_strategies())
        else:
            checks["strategies"] = 0
        checks["opportunities"] = "READY" if getattr(self.services, "opportunities", None) is not None else "UNAVAILABLE"
        checks["learning"] = "READY" if getattr(self.services, "learning", None) is not None else "UNAVAILABLE"
        checks["news_macro"] = "READY" if getattr(self.services, "news_macro", None) is not None else "UNAVAILABLE"
        if checks["scanner"] != "READY" or checks["opportunities"] != "READY":
            blockers.append("Scanner or GlobalOpportunityEngine unavailable")

        self.last_health_check_utc = datetime.now(UTC).isoformat()
        return {
            "passed": len(blockers) == 0,
            "blockers": blockers,
            "checks": checks,
            "checked_at_utc": self.last_health_check_utc,
        }

    async def start(self) -> dict[str, Any]:
        async with self._lock:
            if self.state == MasterControllerState.RUNNING and self._running:
                return {"started": True, "already_running": True, "state": self.state.value, "session_id": self.session_id}

            self.state = MasterControllerState.STARTING
            self.last_error = None
            self._record_event(
                "AUTONOMOUS_START_REQUESTED",
                "Autonomous trading start command received. Checking system services and MT5 connection.",
            )
            pre = self.run_preflight()
            if not pre["passed"]:
                self.state = MasterControllerState.ERROR
                self.last_error = "; ".join(pre["blockers"])
                self._record_event("PREFLIGHT_FAILED", self.last_error, severity="ERROR", details=pre)
                return {"started": False, "state": self.state.value, "preflight": pre}

            self.state = MasterControllerState.INITIALIZING
            self.session_id = self.session_id or f"auto_{uuid.uuid4().hex[:10]}"
            self.session_started_utc = self.session_started_utc or datetime.now(UTC).isoformat()
            self._persist_session()

            # Refresh News & Economic Calendar (M09/M10) non-blockingly
            nm = getattr(self.services, "news_macro", None)
            if nm is not None and hasattr(nm, "sync_news"):
                try:
                    await asyncio.wait_for(nm.sync_news(), timeout=8.0)
                    self.last_news_sync_utc = datetime.now(UTC).isoformat()
                    self._record_event("NEWS_SYNCED", "M09/M10 news and macro calendar synced.")
                except Exception as exc:
                    self._record_event("NEWS_SYNC_WARNING", f"News sync partial: {str(exc)[:100]}", severity="WARNING")

            # Start FundManager + Scanner + Hunter
            fm = getattr(self.services, "fund_manager", None)
            if fm is None:
                self.state = MasterControllerState.ERROR
                self.last_error = "FundManager unavailable"
                return {"started": False, "state": self.state.value, "error": self.last_error}

            fm_res = await fm.start_auto(mode="AUTONOMOUS_DEMO", confirm_demo=True)
            if not fm_res.get("started"):
                self.state = MasterControllerState.ERROR
                self.last_error = str(fm_res.get("reason") or "FundManager failed to start")
                self._record_event("START_FAILED", self.last_error, severity="ERROR", details=fm_res)
                return {"started": False, "state": self.state.value, "fund_manager": fm_res}

            self.state = MasterControllerState.RUNNING
            self._running = True
            self.last_heartbeat_utc = datetime.now(UTC).isoformat()
            self._persist_session()
            self._record_event(
                "AUTONOMOUS_STARTED",
                "Autonomous system is running in DEMO mode. Market scanning has started.",
            )
            try:
                from app.voice.moti_listener import moti_listener_service
                if not moti_listener_service.enabled:
                    moti_listener_service.start(source="LOCAL_SOUNDDEVICE")
            except Exception:
                pass

            if self._supervisor_task is None or self._supervisor_task.done():
                self._supervisor_task = asyncio.create_task(self._supervisor_loop(), name="autonomous_master_supervisor")

            return {"started": True, "state": self.state.value, "session_id": self.session_id, "preflight": pre}

    async def pause(self) -> dict[str, Any]:
        async with self._lock:
            fm = getattr(self.services, "fund_manager", None)
            if fm is not None:
                fn = getattr(fm, "pause_auto", None) or getattr(fm, "pause", None)
                if fn is not None:
                    res = fn()
                    if inspect.isawaitable(res):
                        await res
            self.state = MasterControllerState.PAUSED
            self._persist_session()
            self._record_event("AUTONOMOUS_PAUSED", "New entries blocked; open position monitoring & health checks remain active.")
            return {"state": self.state.value, "session_id": self.session_id}

    async def resume(self) -> dict[str, Any]:
        async with self._lock:
            pre = self.run_preflight()
            if not pre["passed"]:
                self.state = MasterControllerState.DEGRADED
                self.last_error = "; ".join(pre["blockers"])
                self._record_event("RESUME_BLOCKED", self.last_error, severity="WARNING", details=pre)
                return {"resumed": False, "state": self.state.value, "preflight": pre}
            fm = getattr(self.services, "fund_manager", None)
            if fm is not None:
                if getattr(fm, "auto_enabled", False):
                    fn = getattr(fm, "resume_auto", None) or getattr(fm, "resume", None)
                    if fn is not None:
                        res = fn()
                        if inspect.isawaitable(res):
                            await res
                else:
                    await fm.start_auto(mode="AUTONOMOUS_DEMO", confirm_demo=True)
            self.state = MasterControllerState.RUNNING
            self.last_error = None
            self._persist_session()
            self._record_event("AUTONOMOUS_RESUMED", "Full Autonomous DEMO Mode resumed after preflight verification.")
            try:
                from app.voice.moti_listener import moti_listener_service
                if not moti_listener_service.enabled:
                    moti_listener_service.start(source="LOCAL_SOUNDDEVICE")
            except Exception:
                pass
            return {"resumed": True, "state": self.state.value, "session_id": self.session_id}

    async def stop(self) -> dict[str, Any]:
        async with self._lock:
            self._running = False
            if self._supervisor_task is not None and not self._supervisor_task.done():
                self._supervisor_task.cancel()
                try:
                    await self._supervisor_task
                except asyncio.CancelledError:
                    pass
                self._supervisor_task = None
            fm = getattr(self.services, "fund_manager", None)
            if fm is not None:
                fn = getattr(fm, "stop_auto", None) or getattr(fm, "stop", None)
                if fn is not None:
                    res = fn()
                    if inspect.isawaitable(res):
                        await res
            self.state = MasterControllerState.STOPPED
            self._persist_session(ended=True)
            self._record_event("AUTONOMOUS_STOPPED", "Autonomous orchestration stopped gracefully; existing MT5 open positions preserved.")
            return {"stopped": True, "state": self.state.value, "session_id": self.session_id}

    async def emergency_stop(self, *, confirm: bool = False, reason: str = "Operator Emergency Stop") -> dict[str, Any]:
        if not confirm:
            raise ValueError("Explicit confirm=True is required to trigger EMERGENCY STOP.")
        async with self._lock:
            self._running = False
            if self._supervisor_task is not None and not self._supervisor_task.done():
                self._supervisor_task.cancel()
                try:
                    await self._supervisor_task
                except asyncio.CancelledError:
                    pass
                self._supervisor_task = None
            exe = getattr(self.services, "execution", None)
            if exe is not None and getattr(exe, "risk_engine", None) is not None:
                exe.risk_engine.activate_kill_switch(scope="GLOBAL", reason=reason)
            fm = getattr(self.services, "fund_manager", None)
            if fm is not None and hasattr(fm, "stop"):
                await fm.stop()
            self.state = MasterControllerState.EMERGENCY_STOP
            self.last_error = reason
            self._persist_session(ended=True)
            self._record_event("EMERGENCY_STOP", reason, severity="CRITICAL")
            return {"emergency_stopped": True, "state": self.state.value, "session_id": self.session_id}

    async def _supervisor_loop(self) -> None:
        """Continuous health, MT5 recovery, news sync, and worker supervision loop."""
        tick = 0
        while self._running:
            try:
                await asyncio.sleep(15)
                if not self._running:
                    break
                tick += 1
                self.last_heartbeat_utc = datetime.now(UTC).isoformat()
                mt5 = getattr(self.services, "mt5", None)
                mt5_ok = mt5 is not None and mt5.health_check().get("status") == "connected"
                fm = getattr(self.services, "fund_manager", None)

                if not mt5_ok:
                    if self.state != MasterControllerState.RECOVERING:
                        self.state = MasterControllerState.RECOVERING
                        self.last_error = "MT5 disconnected; new trades blocked while attempting recovery."
                        if fm is not None and hasattr(fm, "pause"):
                            fm.pause()
                        self._record_event("MT5_DISCONNECTED", self.last_error, severity="WARNING")
                    if mt5 is not None and hasattr(mt5, "initialize"):
                        try:
                            if mt5.initialize():
                                self.recovery_count += 1
                                self.state = MasterControllerState.RUNNING
                                self.last_error = None
                                if fm is not None and hasattr(fm, "resume"):
                                    fm.resume()
                                self._record_event("MT5_RECOVERED", "MT5 reconnected; autonomous DEMO mode resumed.")
                        except Exception:
                            pass
                elif self.state == MasterControllerState.RUNNING and fm is not None:
                    if not getattr(fm, "auto_enabled", False) and not getattr(fm, "paused", False):
                        self.recovery_count += 1
                        await fm.start_auto(mode="AUTONOMOUS_DEMO", confirm_demo=True)
                        self._record_event("WORKER_RECOVERED", "Restarted FundManager worker automatically.")

                if tick % 20 == 0:
                    nm = getattr(self.services, "news_macro", None)
                    if nm is not None and hasattr(nm, "sync_news"):
                        try:
                            await asyncio.wait_for(nm.sync_news(), timeout=8.0)
                            self.last_news_sync_utc = datetime.now(UTC).isoformat()
                        except Exception:
                            pass
                self._persist_session()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.last_error = str(exc)[:180]
                logger.warning("Autonomous supervisor warning: {}", exc)

    def get_sessions(self, limit: int = 20) -> list[dict[str, Any]]:
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return []
        self._ensure_tables()
        conn = sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT session_id, state, operating_mode, started_at_utc, ended_at_utc, recovery_count, last_error FROM autonomous_sessions ORDER BY started_at_utc DESC LIMIT ?;",
                (max(1, min(limit, 100)),),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_events(self, limit: int = 50) -> list[dict[str, Any]]:
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return []
        self._ensure_tables()
        conn = sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT event_id, session_id, event_type, severity, message, timestamp_utc FROM autonomous_events ORDER BY timestamp_utc DESC LIMIT ?;",
                (max(1, min(limit, 200)),),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_status(self) -> dict[str, Any]:
        pre = self.run_preflight()
        fm = getattr(self.services, "fund_manager", None)
        raw_fm_ov = fm.get_overview() if fm is not None and hasattr(fm, "get_overview") else {}
        fm_ov = raw_fm_ov.model_dump(mode="json") if hasattr(raw_fm_ov, "model_dump") else (raw_fm_ov or {})
        sc = getattr(self.services, "scanner", None)
        sc_ov = sc.get_overview().model_dump(mode="json") if sc is not None else {}
        opp = getattr(self.services, "opportunities", None)
        h_st = opp.get_hunter_status() if opp is not None and hasattr(opp, "get_hunter_status") else {}
        lrn = getattr(self.services, "learning", None)
        lrn_ov = lrn.overview() if lrn is not None and hasattr(lrn, "overview") else {}
        losses = lrn.get_loss_lessons_summary() if lrn is not None and hasattr(lrn, "get_loss_lessons_summary") else {}
        nm = getattr(self.services, "news_macro", None)
        news_cnt = len(getattr(nm, "articles", []) or []) if nm is not None else 0
        exe = getattr(self.services, "execution", None)
        risk_ov = exe.risk_engine.get_overview() if exe is not None and getattr(exe, "risk_engine", None) else {}

        fm_worker_task = (
            (getattr(fm, "_loop_task", None) or getattr(fm, "_worker_task", None))
            if fm is not None
            else None
        )
        fm_worker_running = bool(fm_worker_task is not None and not fm_worker_task.done())
        sup_running = bool(self._supervisor_task is not None and not self._supervisor_task.done())
        fm_state_str = str(fm_ov.get("state", "STOPPED"))

        cooldown_remaining_sec: float | None = None
        next_scan_iso = getattr(fm, "next_scan_utc", None) if fm is not None else None
        if fm_state_str == "COOLDOWN" and next_scan_iso:
            try:
                rem = (datetime.fromisoformat(str(next_scan_iso)) - datetime.now(UTC)).total_seconds()
                cooldown_remaining_sec = round(max(0.0, rem), 1)
            except Exception:
                cooldown_remaining_sec = None

        cooldown_reason = getattr(fm, "cooldown_reason", None) if fm is not None else None
        ftm = getattr(self.services, "forward_monitor", None)
        ftm_state = str(getattr(getattr(ftm, "counters", None), "monitor_state", "") or "")

        if not pre["passed"]:
            effective_state = "BLOCKED"
        elif self.state == MasterControllerState.ERROR:
            effective_state = "ERROR"
        elif self.state == MasterControllerState.PAUSED:
            effective_state = "PAUSED"
        elif self.state == MasterControllerState.STOPPED:
            effective_state = "STOPPED"
        elif self.state == MasterControllerState.RUNNING and not fm_worker_running:
            effective_state = "WORKER_NOT_RUNNING"
        elif fm_state_str in ("SCANNING", "ANALYZING", "EXECUTING", "SIGNAL_GENERATED", "RISK_CHECK"):
            effective_state = fm_state_str
        elif fm_state_str == "COOLDOWN":
            effective_state = "COOLDOWN"
            if not cooldown_reason:
                cooldown_reason = (
                    "Markets closed (WAITING_FOR_MARKET); waiting next scan cycle"
                    if ftm_state == "WAITING_FOR_MARKET"
                    else "Inter-scan cooldown interval"
                )
        elif ftm_state == "WAITING_FOR_MARKET":
            effective_state = "WAITING_FOR_MARKET"
        else:
            effective_state = self.state.value

        scans_done = int(fm_ov.get("scans_completed", 0) or 0)
        sigs_gen = int(fm_ov.get("signals_generated", 0) or 0)
        ord_acc = int(getattr(fm, "orders_accepted", 0) or 0) if fm is not None else 0
        open_cnt = int(fm_ov.get("open_positions_count", 0) or 0)

        workflow_stages = [
            {"stage": "1. Session Initialized", "status": "COMPLETED" if self.session_id else "WAITING"},
            {"stage": "2. Backend & MT5 Connected", "status": "COMPLETED" if pre["checks"].get("mt5") == "connected" else "BLOCKED"},
            {"stage": "3. MT5_DEMO Verified", "status": "COMPLETED" if pre["checks"].get("mt5_live_disabled") else "BLOCKED"},
            {"stage": "4. M01-M24 Services Ready", "status": "COMPLETED" if pre["passed"] else "BLOCKED"},
            {"stage": "5. Autonomous Worker Active", "status": "ACTIVE" if fm_worker_running else ("STOPPED" if self.state == MasterControllerState.STOPPED else "BLOCKED")},
            {"stage": "6. Market Scanning", "status": "ACTIVE" if fm_state_str == "SCANNING" else ("COMPLETED" if scans_done > 0 else "WAITING")},
            {"stage": "7. Fresh Market Data & Regime", "status": "WAITING" if ftm_state == "WAITING_FOR_MARKET" else ("COMPLETED" if scans_done > 0 else "WAITING")},
            {"stage": "8. Strategy & AI Analysis", "status": "COMPLETED" if scans_done > 0 else "WAITING"},
            {"stage": "9. BUY/SELL/WAIT Signal Generation", "status": "COMPLETED" if scans_done > 0 else "WAITING"},
            {"stage": "10. M18 Risk Firewall Validation", "status": "COMPLETED" if sigs_gen > 0 else "WAITING"},
            {"stage": "11. M19 MT5_DEMO Execution", "status": "COMPLETED" if ord_acc > 0 else "WAITING"},
            {"stage": "12. Position & SL/TP Monitoring", "status": "ACTIVE" if open_cnt > 0 else "WAITING"},
            {"stage": "13. Account & History Synchronization", "status": "ACTIVE" if getattr(exe, "account_sync", None) is not None else "WAITING"},
        ]

        display_state = (
            "SYSTEM READY"
            if self.state == MasterControllerState.STOPPED and pre["passed"]
            else effective_state
        )
        return {
            "state": self.state.value,
            "effective_state": effective_state,
            "display_state": display_state,
            "worker_status": {
                "worker_running": fm_worker_running,
                "supervisor_running": sup_running,
                "label": "RUNNING" if fm_worker_running else "WORKER NOT RUNNING",
                "cooldown_reason": cooldown_reason,
                "cooldown_remaining_sec": cooldown_remaining_sec,
            },
            "workflow_stages": workflow_stages,
            "session_id": self.session_id,
            "session_started_utc": self.session_started_utc,
            "last_health_check_utc": self.last_health_check_utc,
            "last_heartbeat_utc": self.last_heartbeat_utc,
            "last_news_sync_utc": self.last_news_sync_utc,
            "recovery_count": self.recovery_count,
            "last_error": self.last_error,
            "preflight": pre,
            "market_intelligence": {
                "total_discovered": sc_ov.get("total_discovered", 0),
                "total_scanned": sc_ov.get("total_scanned", 0),
                "unique_scanned": sc_ov.get("unique_scanned_count", 0),
                "remaining_in_universe": sc_ov.get("remaining_in_universe", 0),
                "batch_number": sc_ov.get("batch_number", 0),
                "ta_analyzed_count": sc_ov.get("ta_analyzed_count", 0),
                "mtf_analyzed_count": sc_ov.get("mtf_analyzed_count", 0),
                "patterns_detected_count": sc_ov.get("patterns_detected_count", 0),
                "signals_generated_count": sc_ov.get("signals_generated_count", 0),
                "signals_rejected_count": sc_ov.get("signals_rejected_count", 0),
                "ranked_opportunities_count": sc_ov.get("ranked_opportunities_count", 0),
                "provider_summaries": sc_ov.get("provider_summaries", []),
                "news_articles_count": news_cnt,
                "hunter_state": h_st.get("state"),
                "min_calibrated_probability": (h_st.get("config") or {}).get("min_calibrated_win_probability", 0.8),
                "pattern_stats": getattr(getattr(self.services, "pattern_scanner", None), "last_scan_stats", {}),
                "unified_signals_total": sc_ov.get("signals_generated_count", 0) or len(getattr(getattr(self.services, "signal_engine", None), "signals", {}) or {}),
                "unified_signals_demo_approved": sum(
                    1
                    for s in (getattr(getattr(self.services, "signal_engine", None), "signals", {}) or {}).values()
                    if getattr(getattr(s, "lifecycle_state", None), "value", "") == "APPROVED"
                    and bool(getattr(s, "execution_eligible", False))
                ),
            },
            "fund_manager": {
                "state": fm_ov.get("state", "STOPPED"),
                "auto_enabled": fm_ov.get("auto_enabled", False),
                "cycles_completed": fm_ov.get("cycles_completed", 0),
                "scans_completed": fm_ov.get("scans_completed", 0),
                "last_scan_utc": getattr(fm, "last_scan_utc", None) if fm is not None else None,
                "current_symbol": getattr(fm, "current_symbol", None) if fm is not None else None,
                "current_timeframe": getattr(fm, "current_timeframe", None) if fm is not None else None,
                "signals_generated": fm_ov.get("signals_generated", 0),
                "signals_rejected": fm_ov.get("signals_rejected", 0),
                "buy_signals": getattr(fm, "buy_signals", 0) if fm is not None else 0,
                "sell_signals": getattr(fm, "sell_signals", 0) if fm is not None else 0,
                "wait_signals": getattr(fm, "wait_signals", 0) if fm is not None else 0,
                "orders_requested": getattr(fm, "orders_requested", 0) if fm is not None else 0,
                "orders_accepted": getattr(fm, "orders_accepted", 0) if fm is not None else 0,
                "orders_rejected": getattr(fm, "orders_rejected", 0) if fm is not None else 0,
                "pre_m18_rejections": getattr(fm, "pre_m18_rejections", 0) if fm is not None else 0,
                "m18_approvals": getattr(fm, "m18_approvals", 0) if fm is not None else 0,
                "m18_rejections": getattr(fm, "m18_rejections", 0) if fm is not None else 0,
                "top_rejection_reason": getattr(fm, "top_rejection_reason", None) if fm is not None else None,
                "current_pipeline_blocker": getattr(fm, "current_pipeline_blocker", None) if fm is not None else None,
                "next_scan_utc": next_scan_iso,
                "open_positions_count": fm_ov.get("open_positions_count", 0),
                "closed_trades_count": fm_ov.get("closed_trades_count", 0),
                "realized_net_pnl": fm_ov.get("realized_net_pnl", 0.0),
                "floating_pnl": fm_ov.get("floating_pnl", 0.0),
                "win_rate_pct": fm_ov.get("win_rate_pct", 0.0),
                "profit_factor": fm_ov.get("profit_factor", 0.0),
            },
            "risk": {
                "global_emergency_stop": risk_ov.get("global_emergency_stop", False),
                "rules_count": risk_ov.get("rules_count", 0),
                "mt5_live_disabled": True,
            },
            "crypto_futures": (
                self.services.crypto_futures.autonomous_summary()
                if getattr(self.services, "crypto_futures", None) is not None
                else None
            ),
            "learning": {
                "verified_training_trades": lrn_ov.get("verified_training_trades", 0),
                "river_samples": (lrn_ov.get("river_online") or {}).get("samples_learned", 0),
                "shadow_observations": lrn_ov.get("shadow_observations_count", 0),
                "losses_analyzed": losses.get("total_losses_analyzed", 0),
                "avoidable_losses": losses.get("avoidable_count", 0),
                "drift_status": (lrn_ov.get("last_feature_drift") or {}).get("status", "UNKNOWN"),
                "champion": lrn_ov.get("champion"),
            },
            "events": self.get_events(limit=25),
        }

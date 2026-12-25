"""Cycle 07: Persistent XAUUSD H1 Forward-Test Monitor & Evidence Counter Ledger."""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

FROZEN_STRATEGY_ID = "VOL_EXPANSION_BREAKOUT"
FROZEN_SYMBOL = "XAUUSD"
FROZEN_TIMEFRAME = "H1"
FROZEN_SHA256 = "e6116100b84e34f39ed5d046af37a9228a4fd8d7b96278df1388c6c27130df7d"
FROZEN_PARAMS: dict[str, Any] = {
    "strategy_id": FROZEN_STRATEGY_ID,
    "version": "1.0.0",
    "symbol": FROZEN_SYMBOL,
    "timeframe": FROZEN_TIMEFRAME,
    "atr_period": 14,
    "squeeze_ratio": 0.90,
    "expansion_mult": 1.25,
    "donchian_bars": 20,
    "sl_atr": 1.8,
    "tp_atr": 3.2,
}


class ForwardCounters(BaseModel):
    monitor_state: str = "WAITING_FOR_MARKET"
    market_open: bool = False
    tick_age_seconds: float | None = None
    h1_bar_age_seconds: float | None = None
    sha256_match: bool = True
    preflight_blockers: list[str] = Field(default_factory=list)
    worker_running: bool = False
    worker_started_utc: str | None = None
    last_heartbeat_utc: str | None = None
    last_successful_eval_utc: str | None = None
    last_tick_utc: str | None = None
    last_h1_bar_utc: str | None = None
    last_db_write_utc: str | None = None
    last_db_write_ok: bool = True
    strategy_id: str = FROZEN_STRATEGY_ID
    symbol: str = FROZEN_SYMBOL
    timeframe: str = FROZEN_TIMEFRAME
    strategy_sha256: str = FROZEN_SHA256
    market_observations: int = 0
    strategy_signals: int = 0
    eligible_signals: int = 0
    hold_decisions: int = 0
    m18_approvals: int = 0
    m18_rejections: int = 0
    test_preflight_rejections: int = 0
    m19_execution_attempts: int = 0
    broker_confirmed_executions: int = 0
    open_positions: int = 0
    resolved_demo_trades: int = 0
    pending_outcomes: int = 0
    last_observed_bar_utc: str | None = None
    last_preflight_utc: str | None = None
    last_preflight_passed: bool = False
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class ForwardTestMonitor:
    """Maintains persistent, restart-safe forward-test counters and market-open preflight."""

    def __init__(self, sqlite_store: Any = None) -> None:
        self.sqlite = sqlite_store
        self.counters = ForwardCounters()
        self._worker_task: asyncio.Task[Any] | None = None
        self._worker_stop_requested = False
        self._ensure_tables()
        self._restore()

    def _ensure_tables(self) -> None:
        if self.sqlite is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS forward_test_counters (
                        monitor_key TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS forward_test_events (
                        event_id TEXT PRIMARY KEY,
                        event_type TEXT NOT NULL,
                        is_test_preflight INTEGER NOT NULL DEFAULT 0,
                        payload_json TEXT NOT NULL,
                        created_at_utc TEXT NOT NULL
                    );
                    """
                )
        except Exception:
            pass

    def _restore(self) -> None:
        if self.sqlite is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                row = conn.execute(
                    "SELECT payload_json FROM forward_test_counters WHERE monitor_key = ?;",
                    (f"{FROZEN_STRATEGY_ID}:{FROZEN_SYMBOL}:{FROZEN_TIMEFRAME}",),
                ).fetchone()
                if row is not None:
                    self.counters = ForwardCounters.model_validate_json(row[0])
        except Exception:
            pass

    def persist(self) -> bool:
        now_iso = datetime.now(UTC).isoformat()
        self.counters.updated_at_utc = now_iso
        if self.sqlite is None:
            self.counters.last_db_write_utc = now_iso
            self.counters.last_db_write_ok = True
            return True
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO forward_test_counters
                        (monitor_key, payload_json, updated_at_utc)
                    VALUES (?, ?, ?);
                    """,
                    (
                        f"{FROZEN_STRATEGY_ID}:{FROZEN_SYMBOL}:{FROZEN_TIMEFRAME}",
                        self.counters.model_dump_json(),
                        now_iso,
                    ),
                )
            self.counters.last_db_write_utc = now_iso
            self.counters.last_db_write_ok = True
            return True
        except Exception:
            self.counters.last_db_write_ok = False
            return False

    @staticmethod
    def compute_frozen_sha256() -> str:
        from app.strategies.library import vol_quant_news_ml_hybrid as vmod

        src = inspect.getsource(vmod._build_volatility_regime)
        return hashlib.sha256(
            (src + json.dumps(FROZEN_PARAMS, sort_keys=True)).encode()
        ).hexdigest()

    def run_market_open_preflight(
        self,
        *,
        exec_health: dict[str, Any],
        tick_bid: float | None,
        tick_ask: float | None,
        tick_age_seconds: float | None,
        h1_bar_age_seconds: float | None,
        h1_bars_count: int,
        trade_mode: int | None,
        spread_points: float | None,
        contract_size: float | None,
        tick_size: float | None,
        tick_value: float | None,
        reconciliation_discrepancies: int,
        strategy_registered: bool,
        max_tick_age_seconds: float = 5.0,
        max_h1_bar_age_seconds: float = 4200.0,
        max_spread_points: float = 35.0,
        sha256_override: str | None = None,
    ) -> dict[str, Any]:
        """Strict 11-point preflight: never infers market-open from trade_mode alone."""
        actual_sha = sha256_override or self.compute_frozen_sha256()
        blockers: list[str] = []

        if exec_health.get("execution_mode") != "MT5_DEMO" or not exec_health.get("mt5_connected"):
            blockers.append("MT5_DEMO not connected")
        if exec_health.get("allow_live_execution") is not False:
            blockers.append("MT5_LIVE must remain disabled")
        if actual_sha != FROZEN_SHA256:
            blockers.append(f"SHA-256 mismatch: {actual_sha}")
        if not strategy_registered:
            blockers.append("VOL_EXPANSION_BREAKOUT not registered")
        if trade_mode != 4:
            blockers.append(f"XAUUSD trade_mode={trade_mode} != 4 (FULL)")
        if not (tick_bid and tick_ask and tick_bid > 0 and tick_ask >= tick_bid):
            blockers.append("Invalid XAUUSD bid/ask")
        if tick_age_seconds is None or tick_age_seconds > max_tick_age_seconds:
            blockers.append(
                f"Market closed or stale tick (age={tick_age_seconds}s > {max_tick_age_seconds}s)"
            )
        if h1_bars_count < 66 or h1_bar_age_seconds is None or h1_bar_age_seconds > max_h1_bar_age_seconds:
            blockers.append(
                f"H1 candle data incomplete/stale (bars={h1_bars_count}, age={h1_bar_age_seconds}s)"
            )
        if spread_points is None or spread_points > max_spread_points:
            blockers.append(f"Spread {spread_points} pts > {max_spread_points} pts")
        if not (contract_size and contract_size > 0 and tick_size and tick_size > 0 and tick_value and tick_value > 0):
            blockers.append("Invalid XAUUSD broker contract/tick specification")
        if reconciliation_discrepancies != 0:
            blockers.append(f"Reconciliation discrepancies={reconciliation_discrepancies}")

        passed = len(blockers) == 0
        is_open = tick_age_seconds is not None and tick_age_seconds <= max_tick_age_seconds
        now_iso = datetime.now(UTC).isoformat()

        if actual_sha != FROZEN_SHA256:
            state = "BLOCKED_HASH_MISMATCH"
        elif not exec_health.get("mt5_connected"):
            state = "PAUSED_MT5_DISCONNECTED"
        elif not is_open:
            state = "WAITING_FOR_MARKET"
        elif passed:
            state = "READY"
        else:
            state = "PAUSED_STALE_DATA"

        self.counters.monitor_state = state
        self.counters.market_open = is_open
        self.counters.tick_age_seconds = tick_age_seconds
        self.counters.h1_bar_age_seconds = h1_bar_age_seconds
        self.counters.sha256_match = actual_sha == FROZEN_SHA256
        self.counters.preflight_blockers = blockers
        self.counters.last_preflight_utc = now_iso
        self.counters.last_preflight_passed = passed
        self.counters.last_heartbeat_utc = now_iso
        self.persist()
        return {
            "passed": passed,
            "monitor_state": state,
            "market_open": is_open,
            "blockers": blockers,
            "sha256": actual_sha,
            "sha256_match": actual_sha == FROZEN_SHA256,
            "counters": self.counters.model_dump(),
        }

    def record_observation(
        self,
        *,
        bar_timestamp_utc: str,
        direction: str,
        is_test_preflight: bool = False,
        m18_approved: bool | None = None,
        m19_attempted: bool = False,
        broker_confirmed: bool = False,
    ) -> bool:
        """Record an observation while keeping preflight tests separate and preventing duplicate bars."""
        if is_test_preflight:
            if m18_approved is False:
                self.counters.test_preflight_rejections += 1
            self.persist()
            return True

        # Duplicate-bar / duplicate-order prevention across reconnects or restarts
        if self.counters.last_observed_bar_utc == bar_timestamp_utc:
            return False

        self.counters.market_observations += 1
        self.counters.last_observed_bar_utc = bar_timestamp_utc
        if direction in ("BUY", "SELL"):
            self.counters.strategy_signals += 1
            self.counters.eligible_signals += 1
            if m18_approved is True:
                self.counters.m18_approvals += 1
            elif m18_approved is False:
                self.counters.m18_rejections += 1
            if m19_attempted:
                self.counters.m19_execution_attempts += 1
            if broker_confirmed:
                self.counters.broker_confirmed_executions += 1
        else:
            self.counters.hold_decisions += 1
        self.persist()
        return True

    def evaluate_live_from_services(self, services: Any) -> dict[str, Any]:
        """Run automatic market-open detection using live MT5/M18/M19/M12 services."""
        exe = getattr(services, "execution", None)
        mt5_svc = getattr(exe, "mt5", None) if exe is not None else None
        exec_h: dict[str, Any] = {}
        if exe is not None:
            for m_name in ("get_execution_health", "get_health", "health_check"):
                if hasattr(exe, m_name):
                    exec_h = getattr(exe, m_name)()
                    break
            if hasattr(exec_h, "model_dump"):
                exec_h = exec_h.model_dump()
            if not exec_h and getattr(exe, "settings", None) is not None:
                exec_h = {
                    "execution_mode": getattr(getattr(exe.settings, "execution_mode", None), "value", str(getattr(exe.settings, "execution_mode", ""))),
                    "allow_live_execution": bool(getattr(exe.settings, "allow_live_execution", False)),
                    "mt5_connected": bool(mt5_svc is not None and getattr(mt5_svc, "is_connected", False)),
                }
        recon_cnt = 0
        if exe is not None and hasattr(exe, "get_reconciliation_status"):
            try:
                recon_cnt = len(exe.get_reconciliation_status().get("discrepancies", []))
            except Exception:
                recon_cnt = 0
        strats = getattr(services, "strategies", None)
        reg_ok = bool(
            strats is not None
            and getattr(strats, "registry", None) is not None
            and strats.registry.get(FROZEN_STRATEGY_ID) is not None
        )

        tick_bid = tick_ask = tick_age_s = h1_age_s = spread_pts = cs_sz = ts_sz = tv_sz = None
        trade_mode = None
        h1_count = 0
        if mt5_svc is not None and getattr(mt5_svc, "is_connected", False):
            try:
                si = mt5_svc.symbol_info(FROZEN_SYMBOL)
                tk = mt5_svc.symbol_info_tick(FROZEN_SYMBOL)
                now = datetime.now(UTC)
                if si is not None:
                    trade_mode = getattr(si, "trade_mode", None)
                    spread_pts = float(getattr(si, "spread", 0.0) or 0.0)
                    cs_sz = float(getattr(si, "trade_contract_size", 0.0) or 0.0)
                    ts_sz = float(getattr(si, "trade_tick_size", 0.0) or 0.0)
                    tv_sz = float(
                        getattr(si, "trade_tick_value_loss", 0.0)
                        or getattr(si, "trade_tick_value", 0.0)
                        or 0.0
                    )
                if tk is not None:
                    tick_bid = float(getattr(tk, "bid", 0.0) or 0.0)
                    tick_ask = float(getattr(tk, "ask", 0.0) or 0.0)
                    t_ts = getattr(tk, "time", None)
                    if t_ts:
                        tick_dt = datetime.fromtimestamp(float(t_ts), tz=UTC)
                        self.counters.last_tick_utc = tick_dt.isoformat()
                        tick_age_s = round((now - tick_dt).total_seconds(), 1)
                tf_c = mt5_svc.get_timeframe_constant("TIMEFRAME_H1") if hasattr(mt5_svc, "get_timeframe_constant") else None
                if tf_c is not None and hasattr(mt5_svc, "copy_rates_from_pos"):
                    rates = mt5_svc.copy_rates_from_pos(FROZEN_SYMBOL, tf_c, 0, 200)
                    if rates is not None and len(rates) > 0:
                        h1_count = len(rates)
                        b_ts = int(rates[-1]["time"])
                        bar_dt = datetime.fromtimestamp(b_ts, tz=UTC)
                        self.counters.last_h1_bar_utc = bar_dt.isoformat()
                        h1_age_s = round((now - bar_dt).total_seconds(), 1)
            except Exception:
                pass

        res = self.run_market_open_preflight(
            exec_health=exec_h,
            tick_bid=tick_bid,
            tick_ask=tick_ask,
            tick_age_seconds=tick_age_s,
            h1_bar_age_seconds=h1_age_s,
            h1_bars_count=h1_count,
            trade_mode=trade_mode,
            spread_points=spread_pts,
            contract_size=cs_sz,
            tick_size=ts_sz,
            tick_value=tv_sz,
            reconciliation_discrepancies=recon_cnt,
            strategy_registered=reg_ok,
        )
        self.counters.last_successful_eval_utc = datetime.now(UTC).isoformat()
        self.persist()
        res["counters"] = self.counters.model_dump()
        return res

    def is_worker_healthy(self, max_heartbeat_age_seconds: float = 60.0) -> bool:
        """Fail closed if worker heartbeat is stale or last SQLite write failed."""
        if not self.counters.worker_running or not self.counters.last_db_write_ok:
            return False
        if not self.counters.last_heartbeat_utc:
            return False
        try:
            hb_dt = datetime.fromisoformat(self.counters.last_heartbeat_utc.replace("Z", "+00:00"))
            return (datetime.now(UTC) - hb_dt).total_seconds() <= max_heartbeat_age_seconds
        except Exception:
            return False

    async def start_worker(self, services: Any, interval_seconds: float = 15.0) -> dict[str, Any]:
        """Start independent background monitor loop with duplicate-worker prevention."""
        if self._worker_task is not None and not self._worker_task.done():
            return {"started": True, "already_running": True}
        self._worker_stop_requested = False
        self.counters.worker_running = True
        self.counters.worker_started_utc = datetime.now(UTC).isoformat()
        self.persist()
        self._worker_task = asyncio.create_task(
            self._worker_loop(services, interval_seconds),
            name="xauusd_h1_forward_monitor_worker",
        )
        return {"started": True, "already_running": False}

    async def stop_worker(self) -> None:
        self._worker_stop_requested = True
        task = self._worker_task
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._worker_task = None
        self.counters.worker_running = False
        self.persist()

    async def _worker_loop(self, services: Any, interval_seconds: float) -> None:
        while not self._worker_stop_requested:
            try:
                self.evaluate_live_from_services(services)
            except Exception:
                pass
            try:
                await asyncio.sleep(max(0.05, interval_seconds))
            except asyncio.CancelledError:
                break

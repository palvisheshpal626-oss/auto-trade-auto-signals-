"""Module 7: Auto Find & Auto Trader Controller (MANUAL | SIGNAL_APPROVAL | AUTONOMOUS_DEMO)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from app.execution.models import ExecutionMode
from app.risk.models import RiskValidationRequest


class AutoTraderMode(StrEnum):
    MANUAL = "MANUAL"
    SIGNAL_APPROVAL = "SIGNAL_APPROVAL"
    AUTONOMOUS_DEMO = "AUTONOMOUS_DEMO"


class AutoTraderConfig(BaseModel):
    mode: AutoTraderMode = AutoTraderMode.MANUAL
    auto_enabled: bool = False
    timeframe: str = "M15"
    max_symbols_to_evaluate: int = Field(default=15, ge=1, le=200)
    min_confidence: float = Field(default=0.60, ge=0.1, le=1.0)
    min_score: float = Field(default=65.0, ge=0.0, le=100.0)
    min_rr: float = Field(default=1.5, ge=1.0, le=10.0)
    cooldown_minutes: int = Field(default=30, ge=1, le=1440)
    scan_interval_sec: int = Field(default=60, ge=15, le=3600)
    confirm_autonomous_demo: bool = False


class AutoTraderController:
    """Scans market universe, validates via M18, and queues or executes in DEMO mode only."""

    def __init__(self, services_ref: Any) -> None:
        self.services = services_ref
        self.config = AutoTraderConfig()
        self.pending_approvals: list[dict[str, Any]] = []
        self.cycle_history: list[dict[str, Any]] = []
        self._last_trade_by_symbol: dict[str, datetime] = {}
        self._loop_task: asyncio.Task[None] | None = None

    def set_mode(self, cfg: AutoTraderConfig) -> AutoTraderConfig:
        if cfg.mode == AutoTraderMode.AUTONOMOUS_DEMO and not cfg.confirm_autonomous_demo:
            raise ValueError(
                "Explicit confirm_autonomous_demo=True required to enable AUTONOMOUS_DEMO mode."
            )
        self.config = cfg
        if cfg.mode == AutoTraderMode.AUTONOMOUS_DEMO and cfg.auto_enabled:
            self.start_auto_loop()
        else:
            self.stop_auto()
        return self.config

    def start_auto_loop(self) -> None:
        if self._loop_task is None or self._loop_task.done():
            self._loop_task = asyncio.create_task(self._auto_loop(), name="auto_trader_demo_loop")

    def stop_auto(self) -> None:
        self.config.auto_enabled = False
        if self._loop_task is not None and not self._loop_task.done():
            self._loop_task.cancel()

    async def _auto_loop(self) -> None:
        while self.config.auto_enabled and self.config.mode == AutoTraderMode.AUTONOMOUS_DEMO:
            try:
                await self.run_cycle()
            except Exception:
                pass
            await asyncio.sleep(float(self.config.scan_interval_sec))

    async def run_cycle(self) -> dict[str, Any]:
        """Scan eligible symbols, evaluate strategies, and route through M18 Risk Firewall."""
        exe = self.services.execution
        if exe.settings.execution_mode == ExecutionMode.MT5_LIVE:
            return {
                "mode": self.config.mode.value,
                "status": "BLOCKED_LIVE_MODE",
                "message": "Auto Trader is strictly restricted to MT5_DEMO mode.",
            }

        if getattr(self.services, "opportunities", None) is not None:
            gscan = await self.services.opportunities.scan_all_markets(
                primary_timeframe=self.config.timeframe,
                max_candidates=self.config.max_symbols_to_evaluate,
                refresh_scanner=False,
            )
            if gscan.best_opportunity is None:
                return {
                    "mode": self.config.mode.value,
                    "status": "NO_TRADE",
                    "evaluated_symbols": gscan.total_scanned,
                    "candidates_found": 0,
                    "executed_count": 0,
                    "candidates": [],
                    "executed": [],
                    "reason": gscan.no_trade_reason,
                }

        _, ranked = self.services.scanner.query_snapshots(limit=self.config.max_symbols_to_evaluate)
        candidates: list[dict[str, Any]] = []
        executed: list[dict[str, Any]] = []

        for snap in ranked:
            sym = snap.broker_symbol
            if not snap.is_tradable:
                continue
            candles = self.services.chart_ta.get_candles(sym, self.config.timeframe, count=120)
            if len(candles) < 60:
                continue
            vote, intent = await self.services.strategies.evaluate_voting(
                sym, timeframe=self.config.timeframe, candles=candles
            )
            direction = intent.direction.value
            conf_val = float(
                getattr(intent, "confidence", None)
                or getattr(intent, "aggregated_score", None)
                or getattr(vote, "confidence", 0.5)
                or 0.5
            )
            if direction not in ("BUY", "SELL") or conf_val < self.config.min_confidence:
                continue

            entry_px = candles[-1].close
            atr_est = max(
                sum(c.high - c.low for c in candles[-14:]) / 14.0,
                entry_px * 0.001,
            )
            sl = round(
                entry_px - 1.5 * atr_est if direction == "BUY" else entry_px + 1.5 * atr_est, 5
            )
            tp = round(
                entry_px + 2.5 * atr_est if direction == "BUY" else entry_px - 2.5 * atr_est, 5
            )

            supp = getattr(vote, "supporting_strategies", None) or getattr(
                vote, "contributing_strategies", None
            )
            cand = {
                "candidate_id": intent.intent_id,
                "symbol": sym,
                "direction": direction,
                "confidence": round(conf_val, 3),
                "entry_price": entry_px,
                "stop_loss": sl,
                "take_profit": tp,
                "strategy_id": supp[0] if supp else "ENSEMBLE",
                "timeframe": self.config.timeframe,
                "created_at_utc": datetime.now(UTC).isoformat(),
            }
            candidates.append(cand)

            if self.config.mode == AutoTraderMode.AUTONOMOUS_DEMO and self.config.auto_enabled:
                now = datetime.now(UTC)
                last_sym_ts = self._last_trade_by_symbol.get(sym)
                if last_sym_ts and (now - last_sym_ts) < timedelta(
                    minutes=self.config.cooldown_minutes
                ):
                    continue
                if any(p.symbol == sym and p.status == "OPEN" for p in exe.positions.values()):
                    continue
                tick = exe.mt5.symbol_info_tick(sym)
                if tick is None:
                    continue
                req = RiskValidationRequest(
                    trade_intent_id=cand["candidate_id"],
                    symbol=sym,
                    direction=direction,
                    entry_price=entry_px,
                    stop_loss=sl,
                    take_profit=tp,
                    strategy_id=cand["strategy_id"],
                    timeframe=self.config.timeframe,
                    account_context="MT5_DEMO",
                    bid=float(getattr(tick, "bid", 0.0) or 0.0),
                    ask=float(getattr(tick, "ask", 0.0) or 0.0),
                    quote_timestamp_utc=now.isoformat(),
                )
                r_res = self.services.risk_engine.validate_trade_intent(req)
                if r_res.approved and r_res.approved_order is not None:
                    ord_obj, _, msg = exe.execute_by_approval_id(r_res.approved_order.approval_id)
                    if ord_obj and ord_obj.status.value == "FILLED":
                        self._last_trade_by_symbol[sym] = now
                    executed.append(
                        {
                            "symbol": sym,
                            "direction": direction,
                            "status": ord_obj.status.value if ord_obj else "REJECTED",
                            "message": msg,
                        }
                    )

        if self.config.mode == AutoTraderMode.SIGNAL_APPROVAL:
            self.pending_approvals = (candidates + self.pending_approvals)[:100]

        summary = {
            "mode": self.config.mode.value,
            "evaluated_symbols": len(ranked),
            "candidates_found": len(candidates),
            "executed_count": len(executed),
            "candidates": candidates[:20],
            "executed": executed,
            "timestamp_utc": datetime.now(UTC).isoformat(),
        }
        self.cycle_history.insert(0, summary)
        self.cycle_history = self.cycle_history[:50]
        return summary

    def status(self) -> dict[str, Any]:
        return {
            "config": self.config.model_dump(),
            "auto_loop_running": bool(self._loop_task and not self._loop_task.done()),
            "pending_approvals_count": len(self.pending_approvals),
            "pending_approvals": self.pending_approvals[:25],
            "recent_cycles": self.cycle_history[:10],
        }

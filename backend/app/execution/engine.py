"""M19 MT5 Execution & Position Management Coordinator with 5s Reconciliation."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

from app.execution.account_sync import MT5AccountSyncEngine
from app.execution.bulk_executor import BulkOrderExecutor
from app.execution.dispatcher import MT5OrderDispatcher
from app.execution.models import (
    ExecutionLifecycleEvent,
    ExecutionMode,
    MT5ActivePosition,
    MT5ExecutionOrder,
    MT5TradeRecord,
    PositionManagementSettings,
    ReconciliationDiscrepancy,
)
from app.execution.position_manager import ActivePositionManager
from app.market_data.mt5_service import MT5Service
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore
from app.risk.engine import IndependentRiskEngine


class MT5ExecutionEngine:
    """Coordinates M19 MT5 dispatch, position management, and 5s broker reconciliation."""

    def __init__(
        self,
        mt5: MT5Service,
        risk_engine: IndependentRiskEngine,
        sqlite_store: SQLiteStore,
        redis_store: RedisStore,
        supabase_store: SupabaseStore,
    ) -> None:
        self.mt5 = mt5
        self.risk_engine = risk_engine
        self.sqlite = sqlite_store
        self.redis = redis_store
        self.supabase = supabase_store

        self.settings = PositionManagementSettings()
        self.pos_manager = ActivePositionManager(mt5=mt5)
        self.dispatcher = MT5OrderDispatcher(
            mt5=mt5, risk_engine=risk_engine, pos_manager=self.pos_manager
        )
        self.bulk = BulkOrderExecutor(mt5=mt5, risk_engine=risk_engine, exe_engine=self)
        self.account_sync = MT5AccountSyncEngine(mt5_svc=mt5, sqlite_store=sqlite_store)

        self.orders: dict[str, MT5ExecutionOrder] = {}
        self.positions: dict[int, MT5ActivePosition] = {}  # keyed by position_ticket
        self.trades: list[MT5TradeRecord] = []
        self.events: list[ExecutionLifecycleEvent] = []
        self.discrepancies: list[ReconciliationDiscrepancy] = []
        self.last_reconciliation_utc: str | None = None
        self._reconcile_task: asyncio.Task[Any] | None = None
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        self._recover_from_sqlite()
        # Live execution always remains disabled by default on startup
        self.settings.allow_live_execution = False
        if self.settings.execution_mode == ExecutionMode.MT5_LIVE:
            self.settings.execution_mode = ExecutionMode.MT5_DEMO

        if self._reconcile_task is None or self._reconcile_task.done():
            self._reconcile_task = asyncio.create_task(self._reconciliation_loop())
        self.account_sync.sync_once(force_full=True)
        await self.account_sync.start_background(interval_seconds=5.0)
        self._started = True
        logger.info(
            "M19 MT5ExecutionEngine started (mode={}, live_enabled={}, orders={}, positions={})",
            self.settings.execution_mode.value,
            self.settings.allow_live_execution,
            len(self.orders),
            len(self.positions),
        )

    async def stop(self) -> None:
        if self._reconcile_task and not self._reconcile_task.done():
            self._reconcile_task.cancel()
        await self.account_sync.stop_background()
        self._persist_all()
        self._started = False
        logger.info("M19 MT5ExecutionEngine stopped")

    def _recover_from_sqlite(self) -> None:
        try:
            s_row = self.sqlite.load_execution_settings()
            if s_row:
                self.settings = PositionManagementSettings(**s_row)
            for o_row in self.sqlite.list_execution_orders(limit=500):
                o = MT5ExecutionOrder(**o_row)
                self.orders[o.internal_order_id] = o
                self.dispatcher._dispatched_idempotency.add(o.idempotency_key)
            for p_row in self.sqlite.list_execution_positions(limit=500):
                p = MT5ActivePosition(**p_row)
                self.positions[p.position_ticket] = p
            self.trades = [
                MT5TradeRecord(**t_row) for t_row in self.sqlite.list_execution_trades(limit=500)
            ]
        except Exception as exc:
            logger.warning("M19 SQLite recovery warning: {}", exc)

    def _persist_all(self) -> None:
        try:
            self.sqlite.save_execution_settings(self.settings.model_dump())
            for o in self.orders.values():
                self.sqlite.upsert_execution_order(o.model_dump())
            for p in self.positions.values():
                self.sqlite.upsert_execution_position(p.model_dump())
            for t in self.trades[:50]:
                self.sqlite.upsert_execution_trade(t.model_dump())
        except Exception as exc:
            logger.warning("M19 SQLite persist warning: {}", exc)

    def _emit_event(
        self,
        event_type: str,
        message: str,
        order_id: str | None = None,
        ticket: int | None = None,
        symbol: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        ev = ExecutionLifecycleEvent(
            event_id=f"mev_{uuid.uuid4().hex[:10]}",
            event_type=event_type,
            internal_order_id=order_id,
            position_ticket=ticket,
            symbol=symbol,
            message=message,
            details=details or {},
        )
        self.events.insert(0, ev)
        if len(self.events) > 500:
            self.events = self.events[:500]
        try:
            self.sqlite.append_execution_event(ev.model_dump())
        except Exception:
            pass

    def execute_by_approval_id(
        self,
        approval_id: str,
        order_type: str = "MARKET",
        requested_price: float | None = None,
    ) -> tuple[MT5ExecutionOrder | None, MT5ActivePosition | None, str]:
        approved = self.risk_engine.approvals.get(approval_id)
        if approved is None:
            return (
                None,
                None,
                f"M18 ApprovedOrder '{approval_id}' not found (M18 approval required).",
            )

        order, pos, msg = self.dispatcher.execute_approved_order(
            approved=approved,
            settings=self.settings,
            order_type=order_type,
            requested_price=requested_price,
        )
        self.orders[order.internal_order_id] = order
        if pos is not None:
            self.positions[pos.position_ticket] = pos
        self._emit_event(
            f"ORDER_{order.status.value}",
            msg,
            order_id=order.internal_order_id,
            ticket=order.position_ticket,
            symbol=order.symbol,
        )
        self._persist_all()
        return order, pos, msg

    def cancel_pending_order(self, ticket: int) -> tuple[bool, str]:
        consts = self.mt5.get_trade_constants()
        res = self.mt5.order_send({"action": consts["TRADE_ACTION_REMOVE"], "order": ticket})
        if res and int(res.get("retcode", -1)) == consts["TRADE_RETCODE_DONE"]:
            for o in self.orders.values():
                if o.broker_order_ticket == ticket:
                    o.status = "CANCELLED"  # type: ignore[assignment]
            self._emit_event(
                "PENDING_CANCELLED", f"Cancelled pending ticket {ticket}", ticket=ticket
            )
            self._persist_all()
            return True, "CANCELLED"
        return False, f"Failed cancelling ticket {ticket}: {res}"

    async def _reconciliation_loop(self) -> None:
        while True:
            try:
                if self.mt5.is_connected:
                    self.reconcile_once()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("M19 reconciliation loop warning: {}", exc)
            await asyncio.sleep(self.settings.reconciliation_interval_seconds)

    def apply_money_settings_to_open_positions(
        self, confirm: bool = False, position_ticket: int | None = None
    ) -> list[dict[str, Any]]:
        """Apply MoneyManagementSettings to open positions when explicitly enabled & confirmed."""
        mm = self.risk_engine.money_settings
        if not confirm:
            raise ValueError("Explicit confirm=True required to modify existing open positions.")
        if not mm.apply_to_existing_positions:
            raise ValueError("apply_to_existing_positions is disabled in MoneyManagementSettings.")

        results: list[dict[str, Any]] = []
        for ticket, pos in self.positions.items():
            if pos.status != "OPEN" or pos.volume <= 0:
                continue
            if position_ticket is not None and ticket != position_ticket:
                continue
            if not mm.apply_to_all_symbols and pos.symbol not in mm.selected_symbols:
                continue
            if not mm.apply_to_all_strategies and pos.strategy_id not in mm.selected_strategies:
                continue

            quote = self.risk_engine.money_calc.calculate_quote(
                symbol=pos.symbol,
                direction=pos.direction,
                volume=pos.volume,
                entry_price=pos.entry_price,
                tp_amount=mm.take_profit_amount if mm.enable_money_tp else None,
                sl_amount=mm.stop_loss_amount if mm.enable_money_sl else None,
                account_currency=mm.account_currency,
                commission_per_lot=mm.estimated_commission_per_lot,
            )
            if not quote.broker_valid and mm.reject_on_broker_mismatch:
                results.append(
                    {
                        "position_ticket": ticket,
                        "symbol": pos.symbol,
                        "applied": False,
                        "errors": quote.validation_errors,
                    }
                )
                continue

            ok, msg = self.pos_manager.modify_sl_tp(
                pos,
                new_sl=quote.calculated_sl_price,
                new_tp=quote.calculated_tp_price,
                enforce_m18_floor=False,
            )
            if ok:
                pos.active_risk_mode = mm.active_risk_mode.value
                pos.configured_tp_money = quote.requested_tp_amount
                pos.configured_sl_money = quote.requested_sl_amount
                self._emit_event(
                    "MONEY_SLTP_APPLIED",
                    f"Applied money SL/TP to ticket={ticket} ({pos.symbol})",
                    ticket=ticket,
                    symbol=pos.symbol,
                    details=quote.model_dump(),
                )
            results.append(
                {
                    "position_ticket": ticket,
                    "symbol": pos.symbol,
                    "applied": ok,
                    "message": msg,
                    "quote": quote.model_dump(),
                }
            )
        self._persist_all()
        return results

    def reconcile_once(self) -> dict[str, Any]:
        """Reconcile actual MT5 broker positions/orders against internal records."""
        now_utc = datetime.now(UTC).isoformat()
        broker_positions = self.mt5.positions_get()
        broker_by_ticket = {int(p["ticket"]): p for p in broker_positions if p.get("ticket")}
        new_discrepancies: list[ReconciliationDiscrepancy] = []

        # 1. Reconcile broker positions -> internal
        for ticket, bp in broker_by_ticket.items():
            sym = str(bp.get("symbol", ""))
            vol = float(bp.get("volume", 0.0) or 0.0)
            b_sl = float(bp.get("sl", 0.0) or 0.0) or None
            b_tp = float(bp.get("tp", 0.0) or 0.0) or None
            b_px = float(bp.get("price_current", bp.get("price_open", 0.0)) or 0.0)
            b_pnl = float(bp.get("profit", 0.0) or 0.0)
            is_buy = int(bp.get("type", 0)) == 0

            if ticket not in self.positions:
                disc = ReconciliationDiscrepancy(
                    discrepancy_id=f"disc_{uuid.uuid4().hex[:8]}",
                    discrepancy_type="UNKNOWN_BROKER_POSITION",
                    symbol=sym,
                    ticket=ticket,
                    details=f"Discovered broker position ticket={ticket} ({vol} {sym}).",
                )
                new_discrepancies.append(disc)
                self.positions[ticket] = MT5ActivePosition(
                    internal_trade_id=f"mtrd_rec_{ticket}",
                    internal_order_id="EXTERNAL_OR_MANUAL",
                    position_ticket=ticket,
                    symbol=sym,
                    direction="BUY" if is_buy else "SELL",
                    volume=vol,
                    initial_volume=vol,
                    entry_price=float(bp.get("price_open", b_px) or b_px),
                    current_price=b_px,
                    sl=b_sl,
                    tp=b_tp,
                    floating_pnl=b_pnl,
                    execution_mode=self.settings.execution_mode,
                    sl_tp_verified=b_sl is not None,
                    last_reconciled_at_utc=now_utc,
                )
            else:
                ip = self.positions[ticket]
                if abs(ip.volume - vol) > 1e-4 or ip.sl != b_sl or ip.tp != b_tp:
                    new_discrepancies.append(
                        ReconciliationDiscrepancy(
                            discrepancy_id=f"disc_{uuid.uuid4().hex[:8]}",
                            discrepancy_type="POSITION_STATE_MISMATCH",
                            symbol=sym,
                            ticket=ticket,
                            details=f"Synced broker vol={vol}, sl={b_sl}, tp={b_tp}.",
                        )
                    )
                ip.volume = vol
                ip.sl = b_sl
                ip.tp = b_tp
                ip.current_price = b_px
                ip.floating_pnl = b_pnl
                ip.swap = float(bp.get("swap", 0.0) or 0.0)
                ip.estimated_net_pnl = round(ip.floating_pnl + ip.commission + ip.swap, 2)
                ip.sl_tp_verified = b_sl is not None
                ip.last_reconciled_at_utc = now_utc

                if ip.configured_tp_money is not None:
                    ip.remaining_to_tp_money = round(
                        ip.configured_tp_money - ip.estimated_net_pnl, 2
                    )
                if ip.configured_sl_money is not None:
                    ip.remaining_to_sl_money = round(
                        ip.configured_sl_money + ip.estimated_net_pnl, 2
                    )

                # Monitor money-based TP/SL thresholds
                if (
                    ip.configured_tp_money is not None
                    and ip.estimated_net_pnl >= ip.configured_tp_money
                ):
                    ok_c, msg_c, tr_c = self.pos_manager.close_position(
                        ip, fraction=1.0, exit_reason="MONEY_TP_REACHED"
                    )
                    if ok_c and tr_c is not None:
                        self.trades.insert(0, tr_c)
                        self._emit_event(
                            "MONEY_TP_CLOSED",
                            f"Closed {ip.symbol} ticket={ticket} at net_pnl={ip.estimated_net_pnl}",
                            ticket=ticket,
                            symbol=ip.symbol,
                        )
                        continue
                elif (
                    ip.configured_sl_money is not None
                    and ip.estimated_net_pnl <= -ip.configured_sl_money
                ):
                    ok_c, msg_c, tr_c = self.pos_manager.close_position(
                        ip, fraction=1.0, exit_reason="MONEY_SL_REACHED"
                    )
                    if ok_c and tr_c is not None:
                        self.trades.insert(0, tr_c)
                        self._emit_event(
                            "MONEY_SL_CLOSED",
                            f"Closed {ip.symbol} ticket={ticket} at net_pnl={ip.estimated_net_pnl}",
                            ticket=ticket,
                            symbol=ip.symbol,
                        )
                        continue

                # Apply automated Break-Even / Trailing Stop if enabled
                if self.settings.break_even_enabled and not ip.break_even_applied:
                    self.pos_manager.apply_break_even(ip, self.settings)
                if self.settings.trailing_enabled and ip.trailing_enabled:
                    self.pos_manager.apply_trailing_stop(ip, self.settings)

        # 2. Detect broker-side closed positions
        for ticket, ip in list(self.positions.items()):
            if ip.status == "OPEN" and ticket not in broker_by_ticket:
                ip.status = "CLOSED"
                ip.volume = 0.0
                ip.last_reconciled_at_utc = now_utc
                new_discrepancies.append(
                    ReconciliationDiscrepancy(
                        discrepancy_id=f"disc_{uuid.uuid4().hex[:8]}",
                        discrepancy_type="BROKER_SIDE_CLOSE",
                        symbol=ip.symbol,
                        ticket=ticket,
                        details=f"Position {ticket} closed on broker; reconciled internally.",
                    )
                )
                actual_exit_px = ip.current_price
                actual_pnl = ip.floating_pnl
                actual_comm = 0.0
                actual_swap = 0.0
                try:
                    deals = self.mt5.history_deals_get(
                        datetime.now(UTC) - timedelta(days=7),
                        datetime.now(UTC) + timedelta(minutes=1),
                    )
                    pos_deals = [d for d in deals if int(d.get("position_id", 0) or 0) == ticket]
                    if pos_deals:
                        actual_pnl = round(
                            sum(float(d.get("profit", 0.0) or 0.0) for d in pos_deals), 2
                        )
                        actual_comm = round(
                            sum(float(d.get("commission", 0.0) or 0.0) for d in pos_deals), 2
                        )
                        actual_swap = round(
                            sum(float(d.get("swap", 0.0) or 0.0) for d in pos_deals), 2
                        )
                        out_deals = [d for d in pos_deals if int(d.get("entry", -1)) == 1]
                        if out_deals:
                            actual_exit_px = float(
                                out_deals[-1].get("price", actual_exit_px) or actual_exit_px
                            )
                except Exception:
                    pass
                self.trades.insert(
                    0,
                    MT5TradeRecord(
                        trade_id=ip.internal_trade_id,
                        internal_order_id=ip.internal_order_id,
                        position_ticket=ticket,
                        symbol=ip.symbol,
                        direction=ip.direction,
                        entry_price=ip.entry_price,
                        exit_price=actual_exit_px,
                        executed_volume=ip.initial_volume,
                        realized_pnl=actual_pnl,
                        commission=actual_comm,
                        swap=actual_swap,
                        strategy_id=ip.strategy_id,
                        phase_id=ip.phase_id or "CYCLE_13_FRESH_DEMO",
                        execution_mode=ip.execution_mode,
                        exit_reason="BROKER_RECONCILED_CLOSE",
                        opened_at_utc=ip.opened_at_utc,
                        closed_at_utc=now_utc,
                    ),
                )

        if new_discrepancies:
            self.discrepancies = (new_discrepancies + self.discrepancies)[:200]
            self._emit_event(
                "RECONCILIATION_SYNC",
                f"Detected {len(new_discrepancies)} broker discrepancy(ies).",
            )

        self.last_reconciliation_utc = now_utc
        self._persist_all()
        return {
            "reconciled_at_utc": now_utc,
            "broker_open_positions": len(broker_by_ticket),
            "new_discrepancies": len(new_discrepancies),
        }

    def status_summary(self) -> dict[str, Any]:
        acct_mode = self.dispatcher.detect_account_trade_mode()
        return {
            "execution_mode": self.settings.execution_mode.value,
            "allow_live_execution": self.settings.allow_live_execution,
            "account_trade_mode": acct_mode.value,
            "mt5_connected": self.mt5.is_connected,
            "kill_switch_active": self.risk_engine.kill_switch.global_emergency_stop,
            "open_positions": len([p for p in self.positions.values() if p.status == "OPEN"]),
            "orders_count": len(self.orders),
            "trades_count": len(self.trades),
            "last_reconciliation_utc": self.last_reconciliation_utc,
            "reconciliation_interval_seconds": self.settings.reconciliation_interval_seconds,
        }

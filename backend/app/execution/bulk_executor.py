"""Module 1: High-Speed Bulk Trade Command Parser, Aggregate M18 Preview & Async Batch Executor."""

from __future__ import annotations

import asyncio
import math
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from loguru import logger
from pydantic import BaseModel, Field

from app.execution.models import ExecutionMode, ExecutionOrderStatus, MT5ExecutionOrder
from app.market_data.mt5_service import MT5Service
from app.risk.engine import IndependentRiskEngine


class BulkCommandParseResult(BaseModel):
    raw_command: str
    action: str | None = None  # OPEN | CLOSE
    direction: str | None = None  # BUY | SELL | ALL
    symbol: str | None = None
    order_count: int | None = None
    lot_size: float | None = None
    close_pct: float | None = None
    sl: float | None = None
    tp: float | None = None
    ambiguous: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    confirmation_prompt: str = ""


class BulkOrderRequest(BaseModel):
    symbol: str = "EURUSD"
    direction: str = "BUY"
    order_count: int = Field(default=1, ge=1, le=500)
    lot_size: float = Field(default=0.01, gt=0.0, le=100.0)
    lot_sizes: list[float] | None = None
    sl: float | None = None
    tp: float | None = None
    confirm: bool = False


class BulkExecutionPreview(BaseModel):
    symbol: str
    direction: str
    order_count: int
    lot_size_per_order: float
    total_volume: float
    entry_price: float | None = None
    current_spread_points: float | None = None
    estimated_margin: float | None = None
    free_margin: float | None = None
    estimated_risk: float | None = None
    sl: float | None = None
    tp: float | None = None
    account_mode: str = "MT5_DEMO"
    risk_approved: bool = False
    safe_max_orders: int = 0
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class BulkOrderItemResult(BaseModel):
    index: int
    idempotency_key: str
    status: str  # PENDING | CONFIRMED | REJECTED | SKIPPED_STOPPED
    broker_order_ticket: int | None = None
    position_ticket: int | None = None
    fill_price: float | None = None
    retcode: int | None = None
    comment: str = ""


class BulkBatchStatus(BaseModel):
    batch_id: str
    symbol: str
    direction: str
    account_mode: str
    requested: int
    submitted: int = 0
    confirmed: int = 0
    rejected: int = 0
    failed: int = 0
    pending: int = 0
    remaining: int = 0
    total_executed_volume: float = 0.0
    emergency_stopped: bool = False
    state: str = "RUNNING"  # RUNNING | COMPLETED | PARTIAL | STOPPED | FAILED
    started_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    finished_at_utc: str | None = None
    results: list[BulkOrderItemResult] = Field(default_factory=list)


def parse_bulk_command(command: str) -> BulkCommandParseResult:
    """Parse structured bulk open/close commands without guessing missing parameters."""
    raw = command.strip()
    upper = re.sub(r"\s+", " ", raw.upper())
    tokens = upper.split(" ") if upper else []

    if not tokens:
        return BulkCommandParseResult(
            raw_command=raw,
            ambiguous=True,
            missing_fields=["action", "symbol", "direction", "order_count"],
            confirmation_prompt=(
                "Empty command. Example: '50 BUY EURUSD 0.01 LOT' or 'CLOSE ALL BUY'."
            ),
        )

    # Extract optional SL/TP
    sl_val: float | None = None
    tp_val: float | None = None
    m_sl = re.search(r"\bSL\s+(\d+(?:\.\d+)?)", upper)
    if m_sl:
        sl_val = float(m_sl.group(1))
    m_tp = re.search(r"\bTP\s+(\d+(?:\.\d+)?)", upper)
    if m_tp:
        tp_val = float(m_tp.group(1))

    # CLOSE commands:
    # CLOSE 50 BUY | CLOSE ALL SELL | CLOSE ALL EURUSD | CLOSE 25% POSITIONS
    if tokens[0] == "CLOSE":
        pct_m = re.search(r"(\d+(?:\.\d+)?)\s*%", upper)
        close_pct = float(pct_m.group(1)) if pct_m else None
        direction = "BUY" if "BUY" in tokens else ("SELL" if "SELL" in tokens else None)
        nums = [int(t) for t in tokens[1:] if re.fullmatch(r"\d+", t)]
        count = nums[0] if nums else None
        ignore = {"CLOSE", "ALL", "BUY", "SELL", "POSITIONS", "POSITION", "SL", "TP"}
        syms = [
            t
            for t in tokens[1:]
            if t not in ignore
            and not re.fullmatch(r"\d+(?:\.\d+)?%?", t)
            and re.fullmatch(r"[A-Z0-9._-]{4,15}", t)
        ]
        symbol = syms[0] if syms else None
        is_all = "ALL" in tokens
        missing: list[str] = []
        if not is_all and count is None and close_pct is None:
            missing.append("count_or_percentage_or_ALL")
        return BulkCommandParseResult(
            raw_command=raw,
            action="CLOSE",
            direction=direction or ("ALL" if (is_all and not symbol) else None),
            symbol=symbol,
            order_count=count,
            close_pct=close_pct,
            ambiguous=len(missing) > 0,
            missing_fields=missing,
            confirmation_prompt=(
                f"Confirm CLOSE ({'ALL' if is_all else (f'{close_pct}%' if close_pct else count)}) "
                f"{direction or ''} {symbol or 'positions'}?"
            ),
        )

    # OPEN commands:
    # 50 BUY EURUSD | 25 SELL XAUUSD | BUY 50 EURUSD 0.01 LOT
    direction = "BUY" if "BUY" in tokens else ("SELL" if "SELL" in tokens else None)
    lot_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:LOT|LOTS)\b", upper)
    lot_size = float(lot_m.group(1)) if lot_m else None

    # First integer token (not part of LOT or SL/TP) is order_count
    cleaned = re.sub(r"\b(?:SL|TP)\s+\d+(?:\.\d+)?", "", upper)
    cleaned = re.sub(r"\d+(?:\.\d+)?\s*(?:LOT|LOTS)\b", "", cleaned)
    int_matches = re.findall(r"\b(\d+)\b", cleaned)
    order_count = int(int_matches[0]) if int_matches else None

    ignore_open = {"BUY", "SELL", "LOT", "LOTS", "SL", "TP", "MARKET"}
    sym_candidates = [
        t
        for t in cleaned.split()
        if t not in ignore_open
        and not re.fullmatch(r"\d+(?:\.\d+)?", t)
        and re.fullmatch(r"[A-Z0-9._-]{4,15}", t)
    ]
    symbol = sym_candidates[0] if sym_candidates else None

    missing_open: list[str] = []
    if direction is None:
        missing_open.append("direction")
    if symbol is None:
        missing_open.append("symbol")
    if order_count is None or order_count < 1:
        missing_open.append("order_count")
    if lot_size is None:
        missing_open.append("lot_size")

    return BulkCommandParseResult(
        raw_command=raw,
        action="OPEN",
        direction=direction,
        symbol=symbol,
        order_count=order_count,
        lot_size=lot_size,
        sl=sl_val,
        tp=tp_val,
        ambiguous=len(missing_open) > 0,
        missing_fields=missing_open,
        confirmation_prompt=(
            f"Missing {', '.join(missing_open)} — please specify before executing."
            if missing_open
            else f"Submit {order_count} separate {direction} {symbol} orders @ {lot_size} lot each "
            f"(Total {round((order_count or 0) * (lot_size or 0.0), 4)} lots)?"
        ),
    )


class BulkOrderExecutor:
    """High-speed asynchronous MT5 batch order executor with M18 aggregate validation."""

    def __init__(
        self, mt5: MT5Service, risk_engine: IndependentRiskEngine, exe_engine: Any
    ) -> None:
        self.mt5 = mt5
        self.risk_engine = risk_engine
        self.exe_engine = exe_engine
        self.batches: dict[str, BulkBatchStatus] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def preview_bulk(self, req: BulkOrderRequest) -> BulkExecutionPreview:
        """Validate aggregate margin, broker specs, and M18 risk limits before execution."""
        acct_mode = self.exe_engine.settings.execution_mode.value
        total_vol = round(req.order_count * req.lot_size, 4)
        blocking: list[str] = []
        warnings: list[str] = []

        if self.exe_engine.settings.execution_mode == ExecutionMode.PAPER:
            blocking.append("MT5 bulk executor requires MT5_DEMO mode (not PAPER).")
        if (
            self.exe_engine.settings.execution_mode == ExecutionMode.MT5_LIVE
            and not self.exe_engine.settings.allow_live_execution
        ):
            blocking.append("MT5_LIVE execution is disabled by safety policy.")

        if self.risk_engine.kill_switch.global_emergency_stop:
            blocking.append("Global Emergency Kill Switch is ACTIVE.")
        if not self.risk_engine.kill_switch.global_trading_enabled:
            blocking.append("Global Auto Trading is DISABLED in M18.")

        if not self.mt5.is_connected:
            blocking.append("MT5 terminal is DISCONNECTED.")
            return BulkExecutionPreview(
                symbol=req.symbol,
                direction=req.direction.upper(),
                order_count=req.order_count,
                lot_size_per_order=req.lot_size,
                total_volume=total_vol,
                account_mode=acct_mode,
                risk_approved=False,
                safe_max_orders=0,
                blocking_reasons=blocking,
            )

        info = self.mt5.symbol_info(req.symbol)
        if info is None:
            blocking.append(f"Symbol '{req.symbol}' not found on connected MT5 broker.")
            return BulkExecutionPreview(
                symbol=req.symbol,
                direction=req.direction.upper(),
                order_count=req.order_count,
                lot_size_per_order=req.lot_size,
                total_volume=total_vol,
                account_mode=acct_mode,
                risk_approved=False,
                safe_max_orders=0,
                blocking_reasons=blocking,
            )

        trade_mode = int(getattr(info, "trade_mode", 0) or 0)
        if trade_mode == 0:
            blocking.append(f"Symbol '{req.symbol}' trading is disabled by broker.")

        v_min = float(getattr(info, "volume_min", 0.01) or 0.01)
        v_max = float(getattr(info, "volume_max", 100.0) or 100.0)
        v_step = float(getattr(info, "volume_step", 0.01) or 0.01)
        if req.lot_size < v_min or req.lot_size > v_max:
            blocking.append(f"Lot size {req.lot_size} outside broker range [{v_min}, {v_max}].")
        if v_step > 0 and abs(req.lot_size - round(req.lot_size / v_step) * v_step) > 1e-6:
            blocking.append(f"Lot size {req.lot_size} not aligned to volume_step {v_step}.")

        tick = self.mt5.symbol_info_tick(req.symbol)
        if tick is None:
            self.mt5.symbol_select(req.symbol, True)
            tick = self.mt5.symbol_info_tick(req.symbol)
        bid = float(getattr(tick, "bid", 0.0) or 0.0) if tick else 0.0
        ask = float(getattr(tick, "ask", 0.0) or 0.0) if tick else 0.0
        point = float(getattr(info, "point", 0.00001) or 0.00001)
        spread_pts = round((ask - bid) / point, 1) if (bid > 0 and ask > 0 and point > 0) else None
        entry_px = ask if req.direction.upper() == "BUY" else bid

        consts = self.mt5.get_trade_constants()
        mt5_act = (
            consts["ORDER_TYPE_BUY"]
            if req.direction.upper() == "BUY"
            else consts["ORDER_TYPE_SELL"]
        )
        est_margin = (
            self.mt5.order_calc_margin(mt5_act, req.symbol, total_vol, entry_px)
            if entry_px > 0
            else None
        )
        acct = self.mt5.get_account_info() or {}
        free_margin = float(acct.get("margin_free", 0.0) or 0.0)
        if est_margin is not None and est_margin > free_margin:
            blocking.append(
                f"Insufficient margin: required {est_margin:.2f} > free {free_margin:.2f}."
            )

        est_risk: float | None = None
        if req.sl is not None and entry_px > 0:
            p_val = self.mt5.order_calc_profit(mt5_act, req.symbol, total_vol, entry_px, req.sl)
            if p_val is not None:
                est_risk = round(abs(float(p_val)), 2)

        # Aggregate M18 Risk Checks (max_open_positions, margin utilization, drawdown)
        rs = self.risk_engine.settings
        existing_pos = len(self.mt5.positions_get())
        remaining_slots = max(0, rs.max_open_positions - existing_pos)
        safe_max = remaining_slots
        if est_margin is not None and est_margin > 0 and req.order_count > 0:
            per_order_margin = est_margin / req.order_count
            if per_order_margin > 0:
                margin_cap = int(math.floor(free_margin / per_order_margin))
                safe_max = min(safe_max, margin_cap)

        if req.order_count > remaining_slots:
            blocking.append(
                f"Aggregate position limit exceeded: {existing_pos} open + {req.order_count} "
                f"requested > max_open_positions ({rs.max_open_positions})."
            )
        if self.risk_engine.drawdown.daily_drawdown_pct >= rs.max_daily_loss_pct:
            blocking.append("Daily maximum loss limit reached in M18.")
        if self.risk_engine.drawdown.total_drawdown_pct >= rs.max_total_drawdown_pct:
            blocking.append("Maximum total drawdown limit reached in M18.")

        ti = self.mt5.get_terminal_info() or {}
        if not ti.get("trade_allowed", False):
            warnings.append(
                "MT5 desktop Algo Trading is currently OFF (terminal_info.trade_allowed=False); "
                "enable Algo Trading in MT5 toolbar before submitting orders."
            )

        return BulkExecutionPreview(
            symbol=req.symbol,
            direction=req.direction.upper(),
            order_count=req.order_count,
            lot_size_per_order=req.lot_size,
            total_volume=total_vol,
            entry_price=entry_px if entry_px > 0 else None,
            current_spread_points=spread_pts,
            estimated_margin=round(est_margin, 2) if est_margin is not None else None,
            free_margin=round(free_margin, 2),
            estimated_risk=est_risk,
            sl=req.sl,
            tp=req.tp,
            account_mode=acct_mode,
            risk_approved=len(blocking) == 0,
            safe_max_orders=max(0, safe_max),
            blocking_reasons=blocking,
            warnings=warnings,
        )

    def start_batch(self, req: BulkOrderRequest) -> BulkBatchStatus:
        """Start an asynchronous MT5 batch execution job after M18 aggregate approval."""
        if not req.confirm:
            raise ValueError("Explicit confirm=True required to start bulk execution.")
        prev = self.preview_bulk(req)
        if not prev.risk_approved:
            raise ValueError(f"M18 Aggregate Risk Rejected: {'; '.join(prev.blocking_reasons)}")

        batch_id = f"bulk_{uuid.uuid4().hex[:10]}"
        status = BulkBatchStatus(
            batch_id=batch_id,
            symbol=req.symbol,
            direction=req.direction.upper(),
            account_mode=self.exe_engine.settings.execution_mode.value,
            requested=req.order_count,
            pending=req.order_count,
            results=[
                BulkOrderItemResult(
                    index=i + 1,
                    idempotency_key=f"{batch_id}_{i + 1}",
                    status="PENDING",
                )
                for i in range(req.order_count)
            ],
        )
        self.batches[batch_id] = status
        self._tasks[batch_id] = asyncio.create_task(self._execute_batch_async(batch_id, req))
        return status

    def emergency_stop(self, batch_id: str) -> BulkBatchStatus | None:
        batch = self.batches.get(batch_id)
        if batch is None:
            return None
        batch.emergency_stopped = True
        return batch

    async def _execute_batch_async(self, batch_id: str, req: BulkOrderRequest) -> None:
        batch = self.batches[batch_id]
        consts = self.mt5.get_trade_constants()
        is_buy = req.direction.upper() == "BUY"
        mt5_type = consts["ORDER_TYPE_BUY"] if is_buy else consts["ORDER_TYPE_SELL"]

        for idx, item in enumerate(batch.results):
            batch.remaining = max(0, batch.requested - idx)
            if batch.emergency_stopped or self.risk_engine.kill_switch.global_emergency_stop:
                item.status = "SKIPPED_STOPPED"
                item.comment = "Halted by Emergency Stop."
                batch.pending = max(0, batch.pending - 1)
                batch.remaining = max(0, batch.remaining - 1)
                continue

            item_lot = (
                float(req.lot_sizes[idx])
                if req.lot_sizes and idx < len(req.lot_sizes)
                else float(req.lot_size)
            )
            tick = self.mt5.symbol_info_tick(req.symbol)
            px = (
                float(getattr(tick, "ask", 0.0) if is_buy else getattr(tick, "bid", 0.0))
                if tick
                else 0.0
            )
            if px <= 0:
                item.status = "REJECTED"
                item.comment = "No live MT5 tick price."
                batch.submitted += 1
                batch.rejected += 1
                batch.failed += 1
                batch.pending = max(0, batch.pending - 1)
                batch.remaining = max(0, batch.remaining - 1)
                continue

            mt5_req: dict[str, Any] = {
                "action": consts["TRADE_ACTION_DEAL"],
                "symbol": req.symbol,
                "volume": item_lot,
                "type": mt5_type,
                "price": px,
                "deviation": 20,
                "type_time": consts["ORDER_TIME_GTC"],
                "type_filling": consts["ORDER_FILLING_IOC"],
                "comment": f"M19_{item.idempotency_key[:14]}",
            }
            if req.sl is not None:
                mt5_req["sl"] = float(req.sl)
            if req.tp is not None:
                mt5_req["tp"] = float(req.tp)
            mt5_req["type_filling"] = self.mt5.select_filling_mode(
                req.symbol, request_template=mt5_req
            )

            res = await asyncio.to_thread(self.mt5.order_send, mt5_req)
            batch.submitted += 1
            batch.pending = max(0, batch.pending - 1)
            batch.remaining = max(0, batch.requested - (idx + 1))

            ret = int(res.get("retcode", -1)) if res else -1
            if ret in (consts["TRADE_RETCODE_DONE"], consts["TRADE_RETCODE_DONE_PARTIAL"]):
                item.status = "CONFIRMED"
                item.retcode = ret
                item.broker_order_ticket = int(res.get("order", 0) or 0) or None
                item.fill_price = float(res.get("price", px) or px)
                item.comment = str(res.get("comment", "CONFIRMED"))
                batch.confirmed += 1
                batch.total_executed_volume = round(batch.total_executed_volume + item_lot, 4)

                # Record in M19 orders & SQLite
                oid = f"mord_{uuid.uuid4().hex[:10]}"
                order_rec = MT5ExecutionOrder(
                    internal_order_id=oid,
                    approval_id=f"bulk_apv_{batch_id}",
                    trade_intent_id=f"bulk_ti_{batch_id}",
                    idempotency_key=item.idempotency_key,
                    execution_mode=self.exe_engine.settings.execution_mode,
                    broker_order_ticket=item.broker_order_ticket,
                    symbol=req.symbol,
                    direction=req.direction.upper(),
                    order_type=f"MARKET_{req.direction.upper()}",
                    requested_volume=item_lot,
                    executed_volume=item_lot,
                    requested_price=px,
                    actual_fill_price=item.fill_price,
                    requested_sl=req.sl or 0.0,
                    requested_tp=req.tp,
                    retcode=ret,
                    broker_comment=item.comment,
                    status=ExecutionOrderStatus.FILLED,
                    sl_tp_verified=req.sl is not None,
                    strategy_id="BULK_CONSOLE",
                    phase_id="CYCLE_13_FRESH_DEMO",
                )
                self.exe_engine.orders[oid] = order_rec
            else:
                # Reconcile uncertain outcome before recording failure (no blind retry)
                reconciled_hit = False
                if res is None or ret < 0:
                    try:
                        live_pos = self.mt5.positions_get(symbol=req.symbol) or []
                        tag = f"M19_{item.idempotency_key[:14]}"
                        for lp in live_pos:
                            lp_comment = (
                                lp.get("comment", "")
                                if isinstance(lp, dict)
                                else getattr(lp, "comment", "")
                            )
                            if str(lp_comment) == tag:
                                reconciled_hit = True
                                item.status = "CONFIRMED"
                                lp_ticket = (
                                    lp.get("ticket", 0)
                                    if isinstance(lp, dict)
                                    else getattr(lp, "ticket", 0)
                                )
                                lp_price = (
                                    lp.get("price_open", px)
                                    if isinstance(lp, dict)
                                    else getattr(lp, "price_open", px)
                                )
                                item.position_ticket = int(lp_ticket or 0) or None
                                item.fill_price = float(lp_price or px)
                                item.comment = (
                                    "Reconciled from MT5 open position after uncertain response"
                                )
                                batch.confirmed += 1
                                batch.total_executed_volume = round(
                                    batch.total_executed_volume + item_lot, 4
                                )
                                break
                    except Exception:
                        pass
                if not reconciled_hit:
                    item.status = "REJECTED"
                    item.retcode = ret
                    if ret == 10027:
                        item.comment = (
                            "MT5 rejected (retcode=10027): AutoTrading disabled in MT5 desktop "
                            "(Ctrl+E to enable)."
                        )
                    elif ret == 10030:
                        item.comment = (
                            "MT5 rejected (retcode=10030): Unsupported filling mode for symbol."
                        )
                    else:
                        item.comment = (
                            str(res.get("comment", "MT5 rejected")) if res else "MT5 unavailable"
                        )
                    batch.rejected += 1
                    batch.failed += 1

            await asyncio.sleep(0.01)

        batch.finished_at_utc = datetime.now(UTC).isoformat()
        if batch.emergency_stopped:
            batch.state = "STOPPED"
        elif batch.confirmed == batch.requested:
            batch.state = "COMPLETED"
        elif batch.confirmed > 0:
            batch.state = "PARTIAL"
        else:
            batch.state = "FAILED"
        try:
            self.exe_engine.reconcile_once()
            self.exe_engine._persist_all()
        except Exception as exc:
            logger.debug("Bulk post-batch reconcile warning: {}", exc)

"""M19 Active Position Manager: SL/TP Modification, Break-Even, Trailing, Partial & Full Close."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from app.execution.models import (
    MT5ActivePosition,
    MT5TradeRecord,
    PositionManagementSettings,
)
from app.market_data.mt5_service import MT5Service


class ActivePositionManager:
    """Manages active MT5 positions while respecting M18 risk boundaries."""

    def __init__(self, mt5: MT5Service) -> None:
        self.mt5 = mt5

    def _symbol_constraints(self, symbol: str) -> dict[str, float]:
        info = self.mt5.symbol_info(symbol)
        if info is None:
            return {
                "point": 0.00001,
                "digits": 5,
                "pip_size": 0.0001,
                "stops_level": 0.0,
                "freeze_level": 0.0,
                "volume_min": 0.01,
                "volume_max": 100.0,
                "volume_step": 0.01,
            }
        point = float(getattr(info, "point", 0.00001) or 0.00001)
        digits = int(getattr(info, "digits", 5) or 5)
        pip_size = point * 10.0 if digits in (3, 5) else point
        return {
            "point": point,
            "digits": float(digits),
            "pip_size": pip_size,
            "stops_level": float(getattr(info, "trade_stops_level", 0) or 0) * point,
            "freeze_level": float(getattr(info, "trade_freeze_level", 0) or 0) * point,
            "volume_min": float(getattr(info, "volume_min", 0.01) or 0.01),
            "volume_max": float(getattr(info, "volume_max", 100.0) or 100.0),
            "volume_step": float(getattr(info, "volume_step", 0.01) or 0.01),
        }

    def modify_sl_tp(
        self,
        pos: MT5ActivePosition,
        new_sl: float | None = None,
        new_tp: float | None = None,
        enforce_m18_floor: bool = True,
    ) -> tuple[bool, str]:
        """Modify SL/TP on MT5 while never widening SL beyond M18 approved floor."""
        target_sl = new_sl if new_sl is not None else pos.sl
        target_tp = new_tp if new_tp is not None else pos.tp

        # Never widen SL beyond original M18 approved SL floor
        if enforce_m18_floor and target_sl is not None and pos.approved_sl_floor is not None:
            if pos.direction == "BUY" and target_sl < pos.approved_sl_floor - 1e-9:
                return False, "Cannot move BUY SL below M18 approved stop floor."
            if pos.direction == "SELL" and target_sl > pos.approved_sl_floor + 1e-9:
                return False, "Cannot move SELL SL above M18 approved stop floor."

        c = self._symbol_constraints(pos.symbol)
        digits = int(c["digits"])
        if target_sl is not None:
            target_sl = round(target_sl, digits)
        if target_tp is not None:
            target_tp = round(target_tp, digits)

        # Avoid duplicate identical modification
        if target_sl == pos.sl and target_tp == pos.tp:
            return True, "NO_CHANGE"

        consts = self.mt5.get_trade_constants()
        req: dict[str, Any] = {
            "action": consts["TRADE_ACTION_SLTP"],
            "position": pos.position_ticket,
            "symbol": pos.symbol,
            "sl": float(target_sl or 0.0),
            "tp": float(target_tp or 0.0),
        }
        res = self.mt5.order_send(req)
        if res is None:
            return False, "MT5 order_send unavailable."
        ret = int(res.get("retcode", -1))
        if ret == consts["TRADE_RETCODE_DONE"]:
            pos.sl = target_sl
            pos.tp = target_tp
            pos.sl_tp_verified = target_sl is not None
            return True, "SL_TP_MODIFIED"
        return False, f"MT5 SL/TP modify rejected (retcode={ret}): {res.get('comment', '')}"

    def apply_break_even(
        self,
        pos: MT5ActivePosition,
        settings: PositionManagementSettings,
    ) -> tuple[bool, str]:
        """Move SL to entry + offset when position profit reaches activation threshold."""
        if pos.break_even_applied:
            return False, "ALREADY_APPLIED"
        c = self._symbol_constraints(pos.symbol)
        pip = c["pip_size"]
        act_dist = settings.break_even_activation_pips * pip
        offset = settings.break_even_offset_pips * pip

        if pos.direction == "BUY":
            if pos.current_price - pos.entry_price < act_dist:
                return False, "THRESHOLD_NOT_MET"
            be_sl = pos.entry_price + offset
            if pos.sl is not None and be_sl <= pos.sl:
                return False, "SL_ALREADY_BETTER"
        else:
            if pos.entry_price - pos.current_price < act_dist:
                return False, "THRESHOLD_NOT_MET"
            be_sl = pos.entry_price - offset
            if pos.sl is not None and be_sl >= pos.sl:
                return False, "SL_ALREADY_BETTER"

        ok, msg = self.modify_sl_tp(pos, new_sl=be_sl, new_tp=pos.tp)
        if ok:
            pos.break_even_applied = True
        return ok, msg

    def apply_trailing_stop(
        self,
        pos: MT5ActivePosition,
        settings: PositionManagementSettings,
    ) -> tuple[bool, str]:
        """Trail SL monotonically in profit direction (BUY up only, SELL down only)."""
        if not pos.trailing_enabled:
            return False, "TRAILING_DISABLED"
        c = self._symbol_constraints(pos.symbol)
        pip = c["pip_size"]
        dist = (pos.trailing_distance_pips or settings.trailing_distance_pips) * pip
        step = settings.trailing_step_pips * pip

        if pos.direction == "BUY":
            cand_sl = pos.current_price - dist
            if pos.sl is not None and cand_sl - pos.sl < step:
                return False, "STEP_NOT_REACHED"
            if cand_sl <= pos.entry_price and pos.sl is None:
                return False, "WAIT_PROFIT"
        else:
            cand_sl = pos.current_price + dist
            if pos.sl is not None and pos.sl - cand_sl < step:
                return False, "STEP_NOT_REACHED"
            if cand_sl >= pos.entry_price and pos.sl is None:
                return False, "WAIT_PROFIT"

        return self.modify_sl_tp(pos, new_sl=cand_sl, new_tp=pos.tp)

    def close_position(
        self,
        pos: MT5ActivePosition,
        fraction: float = 1.0,
        exit_reason: str = "MANUAL_CLOSE",
    ) -> tuple[bool, str, MT5TradeRecord | None]:
        """Close full or partial volume on MT5 broker."""
        c = self._symbol_constraints(pos.symbol)
        v_min = c["volume_min"]
        v_step = c["volume_step"]

        raw_vol = pos.volume if fraction >= 0.999 else pos.volume * fraction
        close_vol = round(math.floor(raw_vol / v_step) * v_step, 4)
        if close_vol < v_min:
            return False, f"Close volume {close_vol} < broker minimum {v_min}.", None
        if close_vol > pos.volume:
            close_vol = pos.volume

        tick = self.mt5.symbol_info_tick(pos.symbol)
        if tick is None:
            return False, f"No live tick available to close {pos.symbol}.", None

        consts = self.mt5.get_trade_constants()
        is_buy = pos.direction == "BUY"
        close_type = consts["ORDER_TYPE_SELL"] if is_buy else consts["ORDER_TYPE_BUY"]
        if isinstance(tick, dict):
            close_px = float(tick.get("bid", 0.0) if is_buy else tick.get("ask", 0.0))
        else:
            close_px = float(getattr(tick, "bid", 0.0) if is_buy else getattr(tick, "ask", 0.0))

        req: dict[str, Any] = {
            "action": consts["TRADE_ACTION_DEAL"],
            "position": pos.position_ticket,
            "symbol": pos.symbol,
            "volume": close_vol,
            "type": close_type,
            "price": close_px,
            "deviation": 20,
            "type_time": consts["ORDER_TIME_GTC"],
            "comment": f"M19_{exit_reason[:16]}",
        }
        req["type_filling"] = self.mt5.select_filling_mode(pos.symbol, req)
        res = self.mt5.order_send(req)
        if res is not None and int(res.get("retcode", -1)) == 10030:
            tried = {req["type_filling"]}
            for alt in (
                consts["ORDER_FILLING_IOC"],
                consts["ORDER_FILLING_FOK"],
                consts["ORDER_FILLING_RETURN"],
            ):
                if alt in tried:
                    continue
                req["type_filling"] = alt
                alt_res = self.mt5.order_send(req)
                if alt_res is not None:
                    res = alt_res
                    if int(res.get("retcode", -1)) != 10030:
                        break
        if res is None:
            return False, "MT5 close order_send unavailable.", None
        ret = int(res.get("retcode", -1))
        if ret != consts["TRADE_RETCODE_DONE"]:
            if ret == 10027:
                return (
                    False,
                    "MT5 close rejected (retcode=10027): AutoTrading is disabled by client "
                    "(terminal_info.trade_allowed=False). Enable 'Algo Trading' (Ctrl+E) in "
                    "the MetaTrader 5 desktop toolbar. Position was NOT closed.",
                    None,
                )
            if ret == 10030:
                return (
                    False,
                    f"MT5 close rejected (retcode=10030) for {pos.symbol}: Unsupported filling "
                    f"mode {req.get('type_filling')} ({res.get('comment', '')}).",
                    None,
                )
            return (
                False,
                f"MT5 close rejected (retcode={ret}) for {pos.symbol} #{pos.position_ticket} "
                f"(vol={close_vol}, filling={req.get('type_filling')}): {res.get('comment', '')}",
                None,
            )

        fill_px = float(res.get("price", close_px) or close_px)
        remaining = round(pos.volume - close_vol, 4)
        pos.volume = remaining
        if remaining <= 0:
            pos.status = "CLOSED"

        tr = MT5TradeRecord(
            trade_id=f"mtrd_{pos.position_ticket}_{int(datetime.now(UTC).timestamp())}",
            internal_order_id=pos.internal_order_id,
            position_ticket=pos.position_ticket,
            symbol=pos.symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=fill_px,
            executed_volume=close_vol,
            realized_pnl=round(pos.floating_pnl * (close_vol / max(pos.initial_volume, 1e-9)), 2),
            commission=pos.commission,
            swap=pos.swap,
            strategy_id=pos.strategy_id,
            phase_id=pos.phase_id or "CYCLE_13_FRESH_DEMO",
            execution_mode=pos.execution_mode,
            exit_reason=exit_reason,
            opened_at_utc=pos.opened_at_utc,
        )
        return True, "CLOSED", tr

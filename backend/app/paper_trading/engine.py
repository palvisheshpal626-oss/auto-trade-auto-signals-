"""M17 Paper Trading Engine Coordinator — Lifecycle, Strategy Integration & Analytics."""

from __future__ import annotations

import asyncio
import math
from datetime import UTC, datetime
from typing import Any

import numpy as np
from loguru import logger

from app.paper_trading.broker import VirtualPaperBroker
from app.paper_trading.models import (
    LeaderboardRow,
    PaperAnalytics,
    PaperEngineStatus,
    PaperEquityPoint,
    PaperLogEntry,
    PaperStrategyConfig,
    PaperTradingMode,
    PositionModifyRequest,
    VirtualAccount,
    VirtualAccountSettings,
    VirtualOrder,
    VirtualOrderRequest,
    VirtualOrderStatus,
    VirtualOrderType,
    VirtualPosition,
    VirtualPositionStatus,
    VirtualQuote,
    VirtualTrade,
)
from app.research.engine import BacktestLabEngine
from app.research.optimizer.engine import OptunaOptimizerEngine
from app.strategies.models import SignalDirection, TradeIntent


class PaperTradingEngine:
    """Central coordinator for M17 Paper Trading, Leaderboard, and Restart Recovery."""

    def __init__(
        self,
        backtest_lab: BacktestLabEngine,
        optimizer: OptunaOptimizerEngine,
    ) -> None:
        self.lab = backtest_lab
        self.optimizer = optimizer
        self.market_data = backtest_lab.market_data
        self.strategy_engine = backtest_lab.strategy_engine
        self.sqlite = backtest_lab.sqlite
        self.redis = backtest_lab.redis
        self.supabase = backtest_lab.supabase

        self.broker = VirtualPaperBroker(
            market_data=self.market_data,
            data_manager=backtest_lab.data_manager,
        )
        self.status: PaperEngineStatus = PaperEngineStatus.STOPPED
        self.mode: PaperTradingMode = PaperTradingMode.MANUAL
        self.strategy_configs: dict[str, PaperStrategyConfig] = {}
        self.equity_curve: list[PaperEquityPoint] = []
        self._monitor_task: asyncio.Task[Any] | None = None
        self.risk_engine: Any = None
        self._started = False

    def attach_risk_engine(self, risk_engine: Any) -> None:
        self.risk_engine = risk_engine

    async def start(self) -> None:
        if self._started:
            return
        self._recover_from_sqlite()
        self._started = True
        logger.info(
            "M17 PaperTradingEngine started (balance={:.2f} {}, open_positions={}, trades={})",
            self.broker.account.balance,
            self.broker.account.currency,
            len(
                [
                    p
                    for p in self.broker.positions.values()
                    if p.status != VirtualPositionStatus.CLOSED
                ]
            ),
            len(self.broker.trades),
        )

    async def stop(self) -> None:
        await self.stop_engine()
        self._persist_all()
        self._started = False
        logger.info("M17 PaperTradingEngine stopped")

    def _recover_from_sqlite(self) -> None:
        """Restore virtual account, orders, open/closed positions, trades, and logs on restart."""
        try:
            acct_row = self.sqlite.load_paper_account()
            if acct_row:
                self.broker.account = VirtualAccount(**acct_row)

            for o_row in self.sqlite.list_paper_orders(limit=500):
                o = VirtualOrder(**o_row)
                self.broker.orders[o.order_id] = o
                self.broker._idempotency_index[o.idempotency_key] = o.order_id

            for p_row in self.sqlite.list_paper_positions(limit=500):
                p = VirtualPosition(**p_row)
                self.broker.positions[p.position_id] = p

            trades = [VirtualTrade(**t_row) for t_row in self.sqlite.list_paper_trades(limit=1000)]
            self.broker.trades = trades

            logs = [PaperLogEntry(**l_row) for l_row in self.sqlite.list_paper_logs(limit=200)]
            self.broker.logs = logs

            self.broker.recalculate_account()
        except Exception as exc:
            logger.warning("M17 SQLite recovery warning: {}", exc)

    def _persist_all(self) -> None:
        try:
            self.sqlite.upsert_paper_account(self.broker.account.model_dump())
            for o in self.broker.orders.values():
                self.sqlite.upsert_paper_order(o.model_dump())
            for p in self.broker.positions.values():
                self.sqlite.upsert_paper_position(p.model_dump())
            for t in self.broker.trades[:50]:
                self.sqlite.upsert_paper_trade(t.model_dump())
            for lg in self.broker.logs[:50]:
                self.sqlite.upsert_paper_log(lg.model_dump())
        except Exception as exc:
            logger.warning("M17 SQLite persist warning: {}", exc)

    async def _cache_redis_state(self) -> None:
        try:
            await self.redis.set_json(
                "aits:paper:account",
                self.broker.account.model_dump(),
                ttl_seconds=60,
            )
        except Exception:
            pass

    def _record_equity_snapshot(self) -> None:
        acc = self.broker.recalculate_account()
        self.equity_curve.append(
            PaperEquityPoint(
                timestamp_utc=acc.updated_at_utc,
                balance=acc.balance,
                equity=acc.equity,
                drawdown_pct=acc.current_drawdown_pct,
                floating_pnl=acc.floating_pnl,
                mode=self.mode.value,
            )
        )
        if len(self.equity_curve) > 1000:
            self.equity_curve = self.equity_curve[-1000:]

    async def start_engine(
        self, mode: PaperTradingMode = PaperTradingMode.AUTOMATED
    ) -> dict[str, Any]:
        self.mode = mode
        self.status = PaperEngineStatus.RUNNING
        if self._monitor_task is None or self._monitor_task.done():
            self._monitor_task = asyncio.create_task(self._monitor_loop())
        self.broker._log("ENGINE_STARTED", f"Paper trading started in {mode.value} mode.")
        self._persist_all()
        return self.overview()

    async def pause_engine(self) -> dict[str, Any]:
        self.status = PaperEngineStatus.PAUSED
        self.broker._log(
            "ENGINE_PAUSED", "Paused new paper entries; existing positions remain monitored."
        )
        self._persist_all()
        return self.overview()

    async def resume_engine(self) -> dict[str, Any]:
        self.status = PaperEngineStatus.RUNNING
        if self._monitor_task is None or self._monitor_task.done():
            self._monitor_task = asyncio.create_task(self._monitor_loop())
        self.broker._log("ENGINE_RESUMED", "Paper trading resumed.")
        self._persist_all()
        return self.overview()

    async def stop_engine(self) -> dict[str, Any]:
        self.status = PaperEngineStatus.STOPPED
        if self._monitor_task and not self._monitor_task.done():
            self._monitor_task.cancel()
        self.broker._log("ENGINE_STOPPED", "Paper trading stopped (open positions preserved).")
        self._persist_all()
        return self.overview()

    async def reset_account(
        self,
        confirm: bool = False,
        settings: VirtualAccountSettings | None = None,
    ) -> VirtualAccount:
        if not confirm:
            raise ValueError(
                "Explicit confirmation (confirm=true) is required to reset virtual account."
            )
        acc = self.broker.reset_account(new_settings=settings)
        self._record_equity_snapshot()
        self._persist_all()
        await self._cache_redis_state()
        return acc

    async def _monitor_loop(self) -> None:
        while self.status in (PaperEngineStatus.RUNNING, PaperEngineStatus.PAUSED):
            try:
                open_syms = {
                    p.symbol
                    for p in self.broker.positions.values()
                    if p.status != VirtualPositionStatus.CLOSED
                }
                pending_syms = {
                    o.symbol
                    for o in self.broker.orders.values()
                    if o.status == VirtualOrderStatus.PENDING
                }
                for sym in open_syms | pending_syms:
                    q = self.broker.get_quote(sym)
                    if q and not q.is_stale:
                        self.broker.process_quote_update(q)
                self._record_equity_snapshot()
                await self._cache_redis_state()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("M17 monitor loop tick warning: {}", exc)
            await asyncio.sleep(1.0)

    def update_settings(self, settings: VirtualAccountSettings) -> VirtualAccount:
        self.broker.account.settings = settings
        self.broker.account.currency = settings.currency
        self.broker.recalculate_account()
        self._persist_all()
        return self.broker.account

    def submit_order(self, req: VirtualOrderRequest) -> VirtualOrder:
        if self.status == PaperEngineStatus.PAUSED and req.mode != PaperTradingMode.MANUAL:
            raise ValueError("Paper trading new entries are currently PAUSED.")
        order = self.broker.submit_order(req)
        self._record_equity_snapshot()
        self._persist_all()
        return order

    def execute_trade_intent(
        self,
        intent: TradeIntent,
        quote_override: VirtualQuote | None = None,
    ) -> VirtualOrder | None:
        """Consume an M14 TradeIntent through mandatory M18 Risk Engine firewall."""
        if intent.validation_status != "VALID" or intent.direction not in (
            SignalDirection.BUY,
            SignalDirection.SELL,
        ):
            return None

        if self.status == PaperEngineStatus.PAUSED:
            return None

        # Fail-closed: M18 Risk Engine is mandatory and unbypassable
        if self.risk_engine is None:
            self.broker._log(
                "RISK_BLOCKED",
                "M18 Risk Engine unavailable; blocking TradeIntent (fail-closed).",
                symbol=intent.symbol,
            )
            return None

        from app.risk.models import RiskValidationRequest

        q = quote_override or self.broker.get_quote(intent.symbol)
        risk_req = RiskValidationRequest(
            trade_intent_id=intent.intent_id,
            symbol=intent.symbol,
            asset_class=intent.asset_class,
            timeframe=intent.timeframe,
            direction=intent.direction.value,
            entry_price=intent.entry_reference,
            stop_loss=intent.stop_loss_reference,
            take_profit=intent.take_profit_reference,
            strategy_id=",".join(intent.strategy_ids) or "M14_VOTING",
            strategy_version=next(iter(intent.strategy_versions.values()), "1.0.0"),
            validation_status=intent.validation_status,
            data_quality=intent.data_quality,
            account_context="PAPER",
            bid=q.bid if q else None,
            ask=q.ask if q else None,
            quote_timestamp_utc=q.timestamp_utc if q else None,
        )
        res = self.risk_engine.validate_trade_intent(risk_req)
        if not res.approved or res.approved_order is None:
            reason = res.rejection.reason if res.rejection else "Rejected by M18 Risk Engine."
            self.broker._log("RISK_REJECTED", reason, symbol=intent.symbol)
            return None

        ao = res.approved_order
        verified, v_msg = self.risk_engine.verify_approved_order(
            ao,
            account_id=self.broker.account.account_id,
            symbol=intent.symbol,
            volume=ao.approved_volume,
            consume=True,
        )
        if not verified:
            self.broker._log("RISK_TOKEN_INVALID", v_msg, symbol=intent.symbol)
            return None

        req = VirtualOrderRequest(
            symbol=intent.symbol,
            asset_class=intent.asset_class,
            timeframe=intent.timeframe,
            order_type=VirtualOrderType.MARKET_BUY
            if intent.direction == SignalDirection.BUY
            else VirtualOrderType.MARKET_SELL,
            direction=intent.direction.value,
            volume=ao.approved_volume,
            stop_loss=ao.stop_loss,
            take_profit=ao.take_profit,
            strategy_id=",".join(intent.strategy_ids) or "M14_VOTING",
            strategy_version=next(iter(intent.strategy_versions.values()), "1.0.0"),
            signal_id=intent.intent_id,
            idempotency_key=f"intent_{intent.intent_id}",
            mode=self.mode,
            entry_reason=intent.decision_explanation,
            quote_override=quote_override,
        )
        return self.submit_order(req)

    def modify_position(
        self, position_id: str, mod: PositionModifyRequest
    ) -> VirtualPosition | None:
        pos = self.broker.positions.get(position_id)
        if pos is None or pos.status == VirtualPositionStatus.CLOSED:
            return None
        if mod.stop_loss is not None:
            pos.stop_loss = mod.stop_loss
        if mod.take_profit is not None:
            pos.take_profit = mod.take_profit
        if mod.trailing_stop_pips is not None:
            pos.trailing_stop_pips = mod.trailing_stop_pips
        if mod.break_even_trigger_pips is not None:
            pos.break_even_trigger_pips = mod.break_even_trigger_pips
        pos.updated_at_utc = datetime.now(UTC).isoformat()
        self.broker._log(
            "POSITION_MODIFIED",
            f"Modified {position_id}",
            symbol=pos.symbol,
            position_id=position_id,
        )
        self._persist_all()
        return pos

    def close_position(
        self,
        position_id: str,
        fraction: float = 1.0,
        quote_override: VirtualQuote | None = None,
    ) -> VirtualTrade | None:
        tr = self.broker.close_position(
            position_id,
            fraction=fraction,
            exit_reason="PARTIAL_CLOSE" if fraction < 0.999 else "MANUAL_CLOSE",
            quote_override=quote_override,
        )
        if tr:
            self._record_equity_snapshot()
            self._persist_all()
        return tr

    def configure_strategy(self, cfg: PaperStrategyConfig) -> PaperStrategyConfig:
        self.strategy_configs[cfg.strategy_id] = cfg
        return cfg

    def list_strategies(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for meta in self.strategy_engine.registry.list_all():
            pcfg = self.strategy_configs.get(meta.strategy_id)
            out.append(
                {
                    "strategy_id": meta.strategy_id,
                    "strategy_name": meta.strategy_name,
                    "category": meta.category.value,
                    "validation_status": meta.validation_status.value,
                    "paper_enabled": pcfg.enabled if pcfg else False,
                    "version": pcfg.version if pcfg else meta.strategy_version,
                    "symbols": pcfg.symbols if pcfg else ["EURUSD"],
                    "timeframes": pcfg.timeframes if pcfg else ["H1"],
                }
            )
        return out

    def compute_analytics(self, include_replay: bool = False) -> PaperAnalytics:
        trades = [
            t
            for t in self.broker.trades
            if include_replay or t.mode != PaperTradingMode.HISTORICAL_REPLAY
        ]
        acc = self.broker.recalculate_account()
        open_cnt = len(
            [p for p in self.broker.positions.values() if p.status != VirtualPositionStatus.CLOSED]
        )
        closed_cnt = len(
            [p for p in self.broker.positions.values() if p.status == VirtualPositionStatus.CLOSED]
        )
        n = len(trades)
        if n == 0:
            return PaperAnalytics(
                initial_balance=acc.initial_balance,
                current_balance=acc.balance,
                current_equity=acc.equity,
                floating_pnl=acc.floating_pnl,
                realized_pnl=acc.realized_pnl,
                open_positions_count=open_cnt,
                closed_positions_count=closed_cnt,
                max_drawdown_pct=acc.max_drawdown_pct,
                current_drawdown_pct=acc.current_drawdown_pct,
                sample_warning="No closed paper trades yet.",
            )

        pnls = np.array([t.net_pnl for t in trades], dtype=np.float64)
        wins = pnls[pnls > 0]
        losses = pnls[pnls < 0]
        gp = float(np.sum(wins)) if len(wins) else 0.0
        gl = float(np.abs(np.sum(losses))) if len(losses) else 0.0
        net = float(np.sum(pnls))
        wr = (len(wins) / n) * 100.0
        pf = gp / gl if gl > 1e-9 else (99.0 if gp > 0 else 0.0)
        avg_w = float(np.mean(wins)) if len(wins) else 0.0
        avg_l = float(np.abs(np.mean(losses))) if len(losses) else 0.0
        avg_rr = (avg_w / avg_l) if avg_l > 1e-9 else (avg_w if avg_w > 0 else 0.0)

        # Sharpe / Sortino on trade returns
        rets = pnls / max(acc.initial_balance, 1e-6)
        std = float(np.std(rets, ddof=1)) if n > 1 else 0.0
        sharpe = (float(np.mean(rets)) / std) * math.sqrt(252.0) if std > 1e-12 else 0.0
        down = rets[rets < 0]
        dstd = float(np.std(down, ddof=1)) if len(down) > 1 else 0.0
        sortino = (float(np.mean(rets)) / dstd) * math.sqrt(252.0) if dstd > 1e-12 else 0.0

        max_cw, max_cl, cw, cl = 0, 0, 0, 0
        for p in pnls:
            if p > 0:
                cw += 1
                cl = 0
                max_cw = max(max_cw, cw)
            elif p < 0:
                cl += 1
                cw = 0
                max_cl = max(max_cl, cl)

        max_dd_dollars = (acc.max_drawdown_pct / 100.0) * acc.peak_equity
        rec = (net / max_dd_dollars) if max_dd_dollars > 1e-9 else (net if net > 0 else 0.0)

        return PaperAnalytics(
            initial_balance=acc.initial_balance,
            current_balance=acc.balance,
            current_equity=acc.equity,
            net_profit=round(net, 2),
            gross_profit=round(gp, 2),
            gross_loss=round(gl, 2),
            floating_pnl=acc.floating_pnl,
            realized_pnl=acc.realized_pnl,
            win_rate=round(wr, 2),
            loss_rate=round(100.0 - wr, 2),
            profit_factor=round(min(pf, 99.0), 4),
            expectancy=round(float(np.mean(pnls)), 2),
            average_win=round(avg_w, 2),
            average_loss=round(avg_l, 2),
            average_rr=round(avg_rr, 2),
            sharpe_ratio=round(sharpe, 4),
            sortino_ratio=round(sortino, 4),
            recovery_factor=round(rec, 4),
            max_drawdown_pct=acc.max_drawdown_pct,
            current_drawdown_pct=acc.current_drawdown_pct,
            max_consecutive_wins=max_cw,
            max_consecutive_losses=max_cl,
            total_trades=n,
            open_positions_count=open_cnt,
            closed_positions_count=closed_cnt,
            average_duration_seconds=round(float(np.mean([t.holding_seconds for t in trades])), 1),
            commission_paid=round(sum(t.commission_cost for t in trades), 2),
            swap_paid=round(sum(t.swap_cost for t in trades), 2),
            slippage_cost=round(sum(t.slippage_cost for t in trades), 2),
            sample_warning=f"Insufficient sample ({n} < 20 trades)." if n < 20 else None,
        )

    def get_leaderboard(self, source: str = "COMBINED") -> list[LeaderboardRow]:
        """Rank strategies across 14 blueprint metrics (Backtest, OOS, Paper, Combined)."""
        rows: list[LeaderboardRow] = []
        validations = {v.strategy_id: v for v in self.lab.get_validations()}
        paper_by_strat: dict[str, list[VirtualTrade]] = {}
        for t in self.broker.trades:
            if t.mode != PaperTradingMode.HISTORICAL_REPLAY:
                paper_by_strat.setdefault(t.strategy_id, []).append(t)

        for meta in self.strategy_engine.registry.list_all():
            sid = meta.strategy_id
            val = validations.get(sid)
            p_trades = paper_by_strat.get(sid, [])

            if source == "PAPER" and not p_trades:
                continue
            if source in ("OOS", "BACKTEST") and val is None:
                continue
            if source == "COMBINED" and val is None and not p_trades:
                continue

            if p_trades and source in ("PAPER", "COMBINED"):
                pnls = [t.net_pnl for t in p_trades]
                wins = [x for x in pnls if x > 0]
                losses = [abs(x) for x in pnls if x < 0]
                gp, gl = sum(wins), sum(losses)
                net = sum(pnls)
                n_tr = len(p_trades)
                wr = (len(wins) / n_tr) * 100.0
                pf = gp / gl if gl > 1e-9 else (99.0 if gp > 0 else 0.0)
                avg_dur = sum(t.holding_seconds for t in p_trades) / n_tr
                rows.append(
                    LeaderboardRow(
                        strategy_id=sid,
                        strategy_name=meta.strategy_name,
                        category=meta.category.value,
                        source="PAPER" if source == "PAPER" else "COMBINED",
                        total_trades=n_tr,
                        net_profit=round(net, 2),
                        win_rate=round(wr, 2),
                        profit_factor=round(min(pf, 99.0), 4),
                        expectancy=round(net / n_tr, 2),
                        max_drawdown_pct=val.oos_max_dd_pct if val else 0.0,
                        sharpe_ratio=val.oos_sharpe if val else 0.0,
                        oos_stability=val.oos_score if val else 0.0,
                        avg_duration_seconds=round(avg_dur, 1),
                        validation_status=meta.validation_status.value,
                        observation_period=f"{p_trades[-1].opened_at_utc[:10]}..{p_trades[0].closed_at_utc[:10]}",
                        sample_sufficient=n_tr >= 20,
                    )
                )
            elif val is not None:
                rows.append(
                    LeaderboardRow(
                        strategy_id=sid,
                        strategy_name=meta.strategy_name,
                        category=meta.category.value,
                        source=source,
                        total_trades=val.oos_trades,
                        win_rate=val.oos_win_rate,
                        profit_factor=val.oos_profit_factor,
                        max_drawdown_pct=val.oos_max_dd_pct,
                        sharpe_ratio=val.oos_sharpe,
                        oos_stability=val.oos_score,
                        validation_status=val.validation_status.value,
                        sample_sufficient=val.oos_trades >= 20,
                    )
                )

        rows.sort(
            key=lambda r: (r.sample_sufficient, r.oos_stability, r.profit_factor), reverse=True
        )
        return rows

    def overview(self) -> dict[str, Any]:
        acc = self.broker.recalculate_account()
        analytics = self.compute_analytics()
        mt5_status = self.market_data.mt5.health_check()
        return {
            "label": "VIRTUAL_PAPER_TRADING",
            "live_trading_enabled": False,
            "mt5_order_send_isolated": True,
            "engine_status": self.status.value,
            "mode": self.mode.value,
            "mt5_market_data": mt5_status,
            "account": acc.model_dump(),
            "analytics": analytics.model_dump(),
            "open_positions_count": analytics.open_positions_count,
            "active_strategies_count": sum(1 for s in self.strategy_configs.values() if s.enabled),
        }

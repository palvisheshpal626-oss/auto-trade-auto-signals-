"""M15 Backtesting Lab Coordinator Engine."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from app.market_data.engine import MarketDataEngine
from app.persistence.duckdb_store import DuckDBStore
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore
from app.research.backtester import VectorizedBacktestRunner
from app.research.cost_engine import TransactionCostEngine
from app.research.data_manager import HistoricalDataManager
from app.research.models import (
    BacktestConfig,
    BacktestRunResult,
    BacktestStatus,
    BatchBacktestResponse,
    MT5TesterStatus,
    StrategyValidationSummary,
)
from app.research.validation import (
    MonteCarloEngine,
    MT5TesterBridge,
    StrategyValidationManager,
    WalkForwardValidator,
)
from app.strategies.engine import StrategyPlatformEngine


class BacktestLabEngine:
    """Central coordinator for M15 Quantitative Backtesting & Strategy Validation."""

    def __init__(
        self,
        market_data: MarketDataEngine,
        strategy_engine: StrategyPlatformEngine,
        sqlite_store: SQLiteStore,
        duckdb_store: DuckDBStore,
        redis_store: RedisStore,
        supabase_store: SupabaseStore,
    ) -> None:
        self.market_data = market_data
        self.strategy_engine = strategy_engine
        self.sqlite = sqlite_store
        self.duckdb = duckdb_store
        self.redis = redis_store
        self.supabase = supabase_store

        self.data_manager = HistoricalDataManager(
            market_data=market_data, duckdb_store=duckdb_store
        )
        self.cost_engine = TransactionCostEngine()
        self.runner = VectorizedBacktestRunner(cost_engine=self.cost_engine)
        self.wf_validator = WalkForwardValidator(runner=self.runner)
        self.mc_engine = MonteCarloEngine()
        self.mt5_bridge = MT5TesterBridge()
        self.validation_manager = StrategyValidationManager(registry=strategy_engine.registry)

        self._runs: dict[str, BacktestRunResult] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}
        self._active_keys: dict[tuple[str, str, str], str] = {}
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        try:
            persisted = self.sqlite.list_backtest_runs(limit=100)
            for row in persisted:
                try:
                    res = BacktestRunResult(**row)
                    self._runs[res.run_id] = res
                except Exception:
                    continue
        except Exception as exc:
            logger.warning("Failed loading persisted M15 runs from SQLite: {}", exc)
        self._started = True
        logger.info("M15 BacktestLabEngine started ({} cached runs)", len(self._runs))

    async def stop(self) -> None:
        for task in list(self._tasks.values()):
            if not task.done():
                task.cancel()
        self._tasks.clear()
        self._active_keys.clear()
        self._started = False
        logger.info("M15 BacktestLabEngine stopped")

    def status_summary(self) -> dict[str, Any]:
        runs = list(self._runs.values())
        return {
            "started": self._started,
            "total_runs": len(runs),
            "active_jobs": sum(1 for t in self._tasks.values() if not t.done()),
            "completed_runs": sum(1 for r in runs if r.status == BacktestStatus.COMPLETED),
            "incomplete_runs": sum(1 for r in runs if r.status == BacktestStatus.INCOMPLETE),
            "datasets_count": len(self.data_manager.list_datasets()),
            "validations_count": len(self.get_validations()),
        }

    async def start_backtest_async(
        self,
        config: BacktestConfig,
        provided_candles: list[dict[str, Any]] | None = None,
    ) -> BacktestRunResult:
        """Queue a backtest asynchronously with duplicate-job prevention."""
        key = (config.strategy_id, config.symbol, config.timeframe.upper())
        existing_id = self._active_keys.get(key)
        if existing_id and existing_id in self._runs:
            existing_run = self._runs[existing_id]
            if existing_run.status in (BacktestStatus.QUEUED, BacktestStatus.RUNNING):
                return existing_run

        run_id = f"bt_{uuid.uuid4().hex[:12]}"
        queued = BacktestRunResult(
            run_id=run_id,
            strategy_id=config.strategy_id,
            symbol=config.symbol,
            timeframe=config.timeframe.upper(),
            status=BacktestStatus.QUEUED,
            config=config,
        )
        self._runs[run_id] = queued
        self._active_keys[key] = run_id
        self.sqlite.upsert_backtest_run(queued.model_dump())

        task = asyncio.create_task(
            self._execute_run(run_id, config, provided_candles=provided_candles)
        )
        self._tasks[run_id] = task
        return queued

    async def run_backtest(
        self,
        config: BacktestConfig,
        provided_candles: list[dict[str, Any]] | None = None,
    ) -> BacktestRunResult:
        """Execute a backtest synchronously and return the final result."""
        run_id = f"bt_{uuid.uuid4().hex[:12]}"
        return await self._execute_run(run_id, config, provided_candles=provided_candles)

    async def run_batch_backtest(
        self,
        config: BacktestConfig,
        provided_candles_map: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
    ) -> BatchBacktestResponse:
        """Run multi-strategy, multi-symbol, and multi-timeframe backtests."""
        strategies = config.strategy_ids or [config.strategy_id]
        symbols = config.symbols or [config.symbol]
        timeframes = config.timeframes or [config.timeframe]

        runs: list[BacktestRunResult] = []
        for sid in strategies:
            for sym in symbols:
                for tf in timeframes:
                    sub_cfg = config.model_copy(
                        update={
                            "strategy_id": sid,
                            "strategy_ids": [],
                            "symbol": sym,
                            "symbols": [],
                            "timeframe": tf.upper(),
                            "timeframes": [],
                        }
                    )
                    candles = (
                        provided_candles_map.get((sym, tf.upper()))
                        if provided_candles_map
                        else None
                    )
                    res = await self.run_backtest(sub_cfg, provided_candles=candles)
                    runs.append(res)

        return BatchBacktestResponse(
            batch_id=f"batch_{uuid.uuid4().hex[:10]}",
            total_runs=len(runs),
            completed_runs=sum(1 for r in runs if r.status == BacktestStatus.COMPLETED),
            incomplete_runs=sum(1 for r in runs if r.status == BacktestStatus.INCOMPLETE),
            failed_runs=sum(1 for r in runs if r.status == BacktestStatus.FAILED),
            runs=runs,
        )

    async def _execute_run(
        self,
        run_id: str,
        config: BacktestConfig,
        provided_candles: list[dict[str, Any]] | None = None,
    ) -> BacktestRunResult:
        t0 = time.perf_counter()
        key = (config.strategy_id, config.symbol, config.timeframe.upper())
        now_utc = datetime.now(UTC).isoformat()

        run = self._runs.get(run_id) or BacktestRunResult(
            run_id=run_id,
            strategy_id=config.strategy_id,
            symbol=config.symbol,
            timeframe=config.timeframe.upper(),
            status=BacktestStatus.RUNNING,
            config=config,
            created_at_utc=now_utc,
        )
        run.status = BacktestStatus.RUNNING
        run.updated_at_utc = datetime.now(UTC).isoformat()
        self._runs[run_id] = run

        try:
            strategy = self.strategy_engine.registry.get(config.strategy_id)
            if strategy is None:
                run.status = BacktestStatus.FAILED
                run.status_reason = f"Strategy '{config.strategy_id}' not found in M12 registry."
                run.duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                self._persist_run(run)
                return run

            # Apply temporary parameter overrides without mutating global registry permanently
            orig_params = dict(strategy.get_metadata().parameters)
            if config.parameter_overrides:
                strategy.get_metadata().parameters.update(config.parameter_overrides)

            try:
                candles, ds_info = await self.data_manager.load_historical_candles(
                    symbol=config.symbol,
                    timeframe=config.timeframe,
                    bar_count=config.bar_count,
                    start_utc=config.start_utc,
                    end_utc=config.end_utc,
                    provided_candles=provided_candles,
                )
                run.dataset_info = ds_info

                if not ds_info.quality.is_valid:
                    run.status = BacktestStatus.INCOMPLETE
                    run.status_reason = (
                        "; ".join(ds_info.quality.issues) or "Insufficient/invalid historical data."
                    )
                    run.duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    run.updated_at_utc = datetime.now(UTC).isoformat()
                    self._persist_run(run)
                    return run

                sym_spec = self.data_manager.get_symbol_spec(config.symbol)
                cost_cfg = self.cost_engine.resolve_effective_config(
                    config.transaction_costs,
                    sym_spec,
                )

                sim = await asyncio.to_thread(
                    self.runner.run_slice,
                    strategy,
                    candles,
                    config,
                    cost_cfg,
                )
                run.trades = sim["trades"]
                run.equity_curve = sim["equity_curve"]
                run.monthly_returns = sim["monthly_returns"]
                run.cost_breakdown = sim["cost_breakdown"]
                run.metrics = sim["metrics"]
                run.vectorbt_stats = sim["vectorbt_stats"]

                if config.walk_forward_enabled:
                    wf = await asyncio.to_thread(
                        self.wf_validator.validate,
                        strategy,
                        candles,
                        config,
                        cost_cfg,
                    )
                    run.walk_forward = wf
                    run.in_sample_metrics = wf.aggregate_is_metrics
                    run.out_of_sample_metrics = wf.aggregate_oos_metrics

                if config.monte_carlo_enabled:
                    mc = await asyncio.to_thread(
                        self.mc_engine.simulate,
                        run.trades,
                        config.initial_balance,
                        config.mc_simulations,
                        config.mc_seed,
                    )
                    run.monte_carlo = mc

                val_summary = self.validation_manager.evaluate_and_update(
                    strategy_id=config.strategy_id,
                    symbol=config.symbol,
                    timeframe=config.timeframe.upper(),
                    wf=run.walk_forward,
                    mc=run.monte_carlo,
                    overall_metrics=run.metrics,
                )
                run.validation_summary = val_summary
                self.sqlite.upsert_strategy_validation(val_summary.model_dump())

                run.status = BacktestStatus.COMPLETED
                run.status_reason = "Completed with realistic transaction costs and validation."
            finally:
                if config.parameter_overrides:
                    strategy.get_metadata().parameters = orig_params

        except asyncio.CancelledError:
            run.status = BacktestStatus.CANCELLED
            run.status_reason = "Backtest cancelled by user."
        except Exception as exc:
            logger.exception("M15 backtest {} failed: {}", run_id, exc)
            run.status = BacktestStatus.FAILED
            run.status_reason = str(exc)
        finally:
            self._active_keys.pop(key, None)
            run.duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            run.updated_at_utc = datetime.now(UTC).isoformat()
            self._runs[run_id] = run
            self._persist_run(run)

        return run

    def _persist_run(self, run: BacktestRunResult) -> None:
        payload = run.model_dump()
        try:
            self.sqlite.upsert_backtest_run(payload)
        except Exception as exc:
            logger.warning("SQLite upsert_backtest_run failed for {}: {}", run.run_id, exc)

        # Optional Supabase metadata persistence if configured
        sb_client = getattr(self.supabase, "database_client", None) or getattr(
            self.supabase, "client", None
        )
        if getattr(self.supabase, "is_configured", False) and sb_client is not None:
            try:
                wf_score = run.walk_forward.oos_score if run.walk_forward else 0.0
                sb_client.table("backtest_runs").upsert(
                    {
                        "run_id": run.run_id,
                        "strategy_id": run.strategy_id,
                        "symbol": run.symbol,
                        "mode": run.mode,
                        "win_rate": run.metrics.win_rate,
                        "profit_factor": run.metrics.profit_factor,
                        "sharpe": run.metrics.sharpe_ratio,
                        "expectancy": run.metrics.expectancy,
                        "max_dd": run.metrics.max_drawdown_pct,
                        "oos_score": wf_score,
                    }
                ).execute()
            except Exception as exc:
                logger.debug("Optional Supabase backtest_runs sync skipped: {}", exc)

    def cancel_run(self, run_id: str) -> BacktestRunResult | None:
        task = self._tasks.get(run_id)
        if task and not task.done():
            task.cancel()
        run = self.get_run(run_id)
        if run and run.status in (BacktestStatus.QUEUED, BacktestStatus.RUNNING):
            run.status = BacktestStatus.CANCELLED
            run.status_reason = "Cancelled by request."
            run.updated_at_utc = datetime.now(UTC).isoformat()
            self._persist_run(run)
        return run

    def get_run(self, run_id: str) -> BacktestRunResult | None:
        if run_id in self._runs:
            return self._runs[run_id]
        row = self.sqlite.get_backtest_run(run_id)
        if row:
            res = BacktestRunResult(**row)
            self._runs[run_id] = res
            return res
        return None

    def list_runs(self, limit: int = 50, strategy_id: str | None = None) -> list[BacktestRunResult]:
        rows = self.sqlite.list_backtest_runs(limit=limit, strategy_id=strategy_id)
        out: list[BacktestRunResult] = []
        for r in rows:
            try:
                res = BacktestRunResult(**r)
                self._runs[res.run_id] = res
                out.append(res)
            except Exception:
                continue
        return out

    def compare_runs(self, run_ids: list[str] | None = None) -> list[dict[str, Any]]:
        runs = [self.get_run(rid) for rid in run_ids] if run_ids else self.list_runs(limit=25)
        rows: list[dict[str, Any]] = []
        for r in runs:
            if not r:
                continue
            oos = r.out_of_sample_metrics or r.metrics
            rows.append(
                {
                    "run_id": r.run_id,
                    "strategy_id": r.strategy_id,
                    "symbol": r.symbol,
                    "timeframe": r.timeframe,
                    "status": r.status.value,
                    "net_profit": r.metrics.net_profit,
                    "win_rate": r.metrics.win_rate,
                    "profit_factor": r.metrics.profit_factor,
                    "sharpe_ratio": r.metrics.sharpe_ratio,
                    "sortino_ratio": r.metrics.sortino_ratio,
                    "expectancy": r.metrics.expectancy,
                    "max_drawdown_pct": r.metrics.max_drawdown_pct,
                    "total_trades": r.metrics.total_trades,
                    "oos_score": r.walk_forward.oos_score if r.walk_forward else 0.0,
                    "oos_profit_factor": oos.profit_factor,
                    "validation_status": r.validation_summary.validation_status.value
                    if r.validation_summary
                    else "UNVALIDATED",
                }
            )
        rows.sort(key=lambda x: (x["oos_score"], x["sharpe_ratio"]), reverse=True)
        return rows

    def get_validations(self) -> list[StrategyValidationSummary]:
        rows = self.sqlite.list_strategy_validations(limit=200)
        return [StrategyValidationSummary(**r) for r in rows]

    def get_mt5_tester_status(
        self,
        symbol: str = "EURUSD",
        timeframe: str = "H1",
        deposit: float = 10_000.0,
    ) -> MT5TesterStatus:
        return self.mt5_bridge.get_status(symbol=symbol, timeframe=timeframe, deposit=deposit)

    def export_report_json(self, run_id: str) -> str | None:
        run = self.get_run(run_id)
        if not run:
            return None
        return json.dumps(run.model_dump(), indent=2, default=str)

    def export_report_csv(self, run_id: str) -> str | None:
        run = self.get_run(run_id)
        if not run:
            return None
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "trade_id",
                "strategy_id",
                "symbol",
                "timeframe",
                "direction",
                "entry_time_utc",
                "exit_time_utc",
                "entry_price",
                "exit_price",
                "lot_size",
                "gross_pnl",
                "spread_cost",
                "commission_cost",
                "slippage_cost",
                "swap_cost",
                "net_pnl",
                "r_multiple",
                "exit_reason",
                "conservative_intrabar_flag",
                "cost_source",
            ]
        )
        for t in run.trades:
            writer.writerow(
                [
                    t.trade_id,
                    t.strategy_id,
                    t.symbol,
                    t.timeframe,
                    t.direction,
                    t.entry_time_utc,
                    t.exit_time_utc,
                    t.entry_price,
                    t.exit_price,
                    t.lot_size,
                    t.gross_pnl,
                    t.spread_cost,
                    t.commission_cost,
                    t.slippage_cost,
                    t.swap_cost,
                    t.net_pnl,
                    t.r_multiple,
                    t.exit_reason,
                    t.conservative_intrabar_flag,
                    t.cost_source.value,
                ]
            )
        return buf.getvalue()

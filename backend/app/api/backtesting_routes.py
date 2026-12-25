"""FastAPI routes for M15 Advanced Backtesting & Strategy Validation Lab."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from app.research.engine import BacktestLabEngine
from app.research.models import BacktestConfig

router = APIRouter(prefix="/api/v1/backtesting", tags=["M15 Backtesting Lab"])


def _engine(request: Request) -> BacktestLabEngine:
    return request.app.state.services.backtest_lab


class RunBacktestPayload(BaseModel):
    config: BacktestConfig
    async_mode: bool = False
    candles: list[dict[str, Any]] | None = None


class DatasetSyncPayload(BaseModel):
    symbol: str = "EURUSD"
    timeframe: str = "H1"
    bar_count: int = Field(default=500, ge=50, le=20_000)
    candles: list[dict[str, Any]] | None = None
    force_refresh: bool = False


class ComparePayload(BaseModel):
    run_ids: list[str] | None = None


@router.get("/status")
async def get_backtesting_status(request: Request) -> dict[str, Any]:
    return _engine(request).status_summary()


@router.get("/datasets")
async def list_datasets(request: Request) -> list[dict[str, Any]]:
    return [d.model_dump() for d in _engine(request).data_manager.list_datasets()]


@router.post("/datasets/sync")
async def sync_dataset(request: Request, payload: DatasetSyncPayload) -> dict[str, Any]:
    eng = _engine(request)
    candles, info = await eng.data_manager.load_historical_candles(
        symbol=payload.symbol,
        timeframe=payload.timeframe,
        bar_count=payload.bar_count,
        provided_candles=payload.candles,
        force_refresh=payload.force_refresh,
    )
    if candles and info.parquet_path is None:
        path = eng.data_manager.save_parquet(payload.symbol, payload.timeframe, candles)
        info.parquet_path = str(path)
    return info.model_dump()


@router.post("/run")
async def run_backtest(request: Request, payload: RunBacktestPayload) -> dict[str, Any]:
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    eng = _engine(request)
    cfg = payload.config
    task_id = f"bt-{cfg.symbol}-{cfg.strategy_id}-{uuid4().hex[:6]}"
    if payload.async_mode:
        res = await eng.start_backtest_async(cfg, provided_candles=payload.candles)
        record_task_event(
            task_id=task_id,
            task_type="BACKTEST",
            source_module="M15",
            action_name=f"Backtest {cfg.strategy_id} on {cfg.symbol}",
            symbol=cfg.symbol,
            timeframe=cfg.timeframe,
            stage="STARTED",
            status="RUNNING",
            result_summary=f"Async backtest started (run {res.run_id}).",
            speak_text=f"{cfg.symbol} {cfg.timeframe} par {cfg.strategy_id} backtest start ho gaya hai.",
            speak_text_en=f"Started {cfg.strategy_id} backtest on {cfg.symbol} {cfg.timeframe}.",
            priority=SpeechPriority.NORMAL,
            cooldown_sec=2.0,
        )
    else:
        res = await eng.run_backtest(cfg, provided_candles=payload.candles)
        m = res.metrics
        trades = int(getattr(m, "total_trades", 0) or 0)
        wr = float(getattr(m, "win_rate", 0.0) or 0.0)
        net = float(getattr(m, "net_profit", 0.0) or 0.0)
        pf = float(getattr(m, "profit_factor", 0.0) or 0.0)
        dd = float(getattr(m, "max_drawdown_pct", 0.0) or 0.0)
        summary = f"{cfg.strategy_id} on {cfg.symbol} {cfg.timeframe}: {trades} trades, {wr:.1f}% win rate, ${net:.2f} net, PF {pf:.2f}, DD {dd:.2f}%."
        record_task_event(
            task_id=task_id,
            task_type="BACKTEST",
            source_module="M15",
            action_name=f"Backtest {cfg.strategy_id} on {cfg.symbol}",
            symbol=cfg.symbol,
            timeframe=cfg.timeframe,
            stage="COMPLETED",
            status="COMPLETED",
            result_summary=summary,
            speak_text=(
                f"{cfg.symbol} par {cfg.strategy_id} backtest complete. "
                + (
                    "Sample size abhi insufficient hai."
                    if trades < 5
                    else f"{trades} trades, win rate {wr:.1f}%, net profit ${net:.2f}, profit factor {pf:.2f}."
                )
            ),
            speak_text_en=summary,
            priority=SpeechPriority.HIGH,
            cooldown_sec=2.0,
        )
    return res.model_dump()


@router.post("/batch")
async def run_batch_backtest(request: Request, config: BacktestConfig) -> dict[str, Any]:
    res = await _engine(request).run_batch_backtest(config)
    return res.model_dump()


class MultiMarketBatchRequest(BaseModel):
    market_scope: str = "ALL_FOREX"  # ALL_MARKETS | ALL_FOREX | ALL_CRYPTO | SELECTED
    symbols: list[str] | None = None
    strategy_ids: list[str] = Field(default_factory=lambda: ["TF_01", "BR_01", "MR_01"])
    timeframe: str = "H1"
    bar_count: int = Field(default=500, ge=100, le=5000)
    limit_symbols: int = Field(default=6, ge=1, le=20)


@router.post("/batch-multi")
async def run_multi_market_batch_backtest(
    request: Request, payload: MultiMarketBatchRequest
) -> dict[str, Any]:
    """Run independent per-symbol x per-strategy backtests with separate run IDs."""
    services = request.app.state.services
    engine = _engine(request)
    syms: list[str] = []
    if payload.symbols:
        syms = [s.strip().upper() for s in payload.symbols if s.strip()]
    else:
        _, snaps = services.scanner.query_snapshots(limit=350)
        scope = payload.market_scope.upper()
        for sn in snaps:
            if not getattr(sn, "is_tradable", True):
                continue
            cat = getattr(getattr(sn, "category", None), "value", str(getattr(sn, "category", "")))
            if scope == "ALL_FOREX" and cat != "FOREX":
                continue
            if scope == "ALL_CRYPTO" and cat != "CRYPTO":
                continue
            if sn.broker_symbol not in syms:
                syms.append(sn.broker_symbol)
            if len(syms) >= payload.limit_symbols:
                break

    runs: list[dict[str, Any]] = []
    for sym in syms[: payload.limit_symbols]:
        for sid in payload.strategy_ids:
            try:
                cfg = BacktestConfig(
                    symbol=sym,
                    strategy_id=sid,
                    timeframe=payload.timeframe,
                    bar_count=payload.bar_count,
                )
                run_res = await engine.run_backtest(cfg)
                m = run_res.metrics
                runs.append(
                    {
                        "run_id": run_res.run_id,
                        "symbol": sym,
                        "strategy_id": sid,
                        "timeframe": payload.timeframe,
                        "total_trades": m.total_trades,
                        "win_rate": m.win_rate,
                        "profit_factor": m.profit_factor,
                        "net_profit": m.net_profit,
                        "expectancy": m.expectancy,
                        "max_drawdown_pct": m.max_drawdown_pct,
                        "sample_status": "INSUFFICIENT_SAMPLE" if m.total_trades < 20 else "VALIDATED_SAMPLE",
                    }
                )
            except Exception:
                continue

    runs.sort(key=lambda r: (r["expectancy"], r["profit_factor"]), reverse=True)
    return {
        "market_scope": payload.market_scope,
        "timeframe": payload.timeframe,
        "runs_completed": len(runs),
        "leaderboard": runs,
    }


@router.get("/runs")
async def list_backtest_runs(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    strategy_id: str | None = None,
) -> list[dict[str, Any]]:
    return [
        r.model_dump() for r in _engine(request).list_runs(limit=limit, strategy_id=strategy_id)
    ]


@router.get("/runs/{run_id}")
async def get_backtest_run(request: Request, run_id: str) -> dict[str, Any]:
    run = _engine(request).get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Backtest run '{run_id}' not found.")
    return run.model_dump()


@router.post("/runs/{run_id}/cancel")
async def cancel_backtest_run(request: Request, run_id: str) -> dict[str, Any]:
    run = _engine(request).cancel_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Backtest run '{run_id}' not found.")
    return run.model_dump()


@router.get("/runs/{run_id}/trades")
async def get_run_trades(request: Request, run_id: str) -> list[dict[str, Any]]:
    run = _engine(request).get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Backtest run '{run_id}' not found.")
    return [t.model_dump() for t in run.trades]


@router.get("/runs/{run_id}/equity")
async def get_run_equity(request: Request, run_id: str) -> list[dict[str, Any]]:
    run = _engine(request).get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Backtest run '{run_id}' not found.")
    return [e.model_dump() for e in run.equity_curve]


@router.get("/runs/{run_id}/walk-forward")
async def get_run_walk_forward(request: Request, run_id: str) -> dict[str, Any]:
    run = _engine(request).get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Backtest run '{run_id}' not found.")
    if run.walk_forward is None:
        return {"run_id": run_id, "walk_forward": None}
    return run.walk_forward.model_dump()


@router.get("/runs/{run_id}/monte-carlo")
async def get_run_monte_carlo(request: Request, run_id: str) -> dict[str, Any]:
    run = _engine(request).get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Backtest run '{run_id}' not found.")
    if run.monte_carlo is None:
        return {"run_id": run_id, "monte_carlo": None}
    return run.monte_carlo.model_dump()


@router.get("/runs/{run_id}/export/json")
async def export_run_json(request: Request, run_id: str) -> Response:
    payload = _engine(request).export_report_json(run_id)
    if payload is None:
        raise HTTPException(status_code=404, detail=f"Backtest run '{run_id}' not found.")
    return Response(
        content=payload,
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename={run_id}.json"},
    )


@router.get("/runs/{run_id}/export/csv")
async def export_run_csv(request: Request, run_id: str) -> Response:
    payload = _engine(request).export_report_csv(run_id)
    if payload is None:
        raise HTTPException(status_code=404, detail=f"Backtest run '{run_id}' not found.")
    return Response(
        content=payload,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={run_id}_trades.csv"},
    )


@router.post("/compare")
async def compare_backtest_runs(request: Request, payload: ComparePayload) -> list[dict[str, Any]]:
    return _engine(request).compare_runs(payload.run_ids)


@router.get("/validations")
async def list_strategy_validations(request: Request) -> list[dict[str, Any]]:
    return [v.model_dump() for v in _engine(request).get_validations()]


@router.get("/mt5-tester/status")
async def get_mt5_tester_status(
    request: Request,
    symbol: str = "EURUSD",
    timeframe: str = "H1",
    deposit: float = 10_000.0,
) -> dict[str, Any]:
    return (
        _engine(request)
        .get_mt5_tester_status(symbol=symbol, timeframe=timeframe, deposit=deposit)
        .model_dump()
    )

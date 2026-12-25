"""FastAPI routes for M20 Portfolio, M21 Self-Learning, M23 Audit Logs & M24 Supabase Sync."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.learning.models import GovernanceActionPayload, RegisterCandidatePayload

router = APIRouter(tags=["M20-M24 Platform Analytics, Learning, Audit & Sync"])


class RecordLogPayload(BaseModel):
    category: str = "SYSTEM"
    event_type: str = "MANUAL_NOTE"
    message: str
    level: str = "INFO"
    symbol: str | None = None
    details: dict[str, Any] = {}


# --- M20 Portfolio Analytics ---


@router.get("/api/v1/portfolio/report")
async def get_portfolio_report(request: Request, execution_mode: str = "PAPER") -> dict[str, Any]:
    return request.app.state.services.portfolio.build_report(execution_mode).model_dump()


@router.get("/api/v1/portfolio/attribution/strategies")
async def get_strategy_attribution(
    request: Request, execution_mode: str = "PAPER"
) -> list[dict[str, Any]]:
    rep = request.app.state.services.portfolio.build_report(execution_mode)
    return [r.model_dump() for r in rep.strategy_attribution]


@router.get("/api/v1/portfolio/attribution/symbols")
async def get_symbol_attribution(
    request: Request, execution_mode: str = "PAPER"
) -> list[dict[str, Any]]:
    rep = request.app.state.services.portfolio.build_report(execution_mode)
    return [r.model_dump() for r in rep.symbol_attribution]


@router.get("/api/v1/portfolio/charts")
async def get_portfolio_charts(request: Request, execution_mode: str = "PAPER") -> dict[str, Any]:
    return request.app.state.services.portfolio.build_report(execution_mode).charts.model_dump()


class PnlResetPayload(BaseModel):
    confirm: bool = False


@router.get("/api/v1/portfolio/pnl-period")
async def get_portfolio_pnl_period(
    request: Request,
    period: str = Query(default="ALL_TIME"),
) -> dict[str, Any]:
    from app.execution.pnl_reporting import build_period_pnl_report

    return build_period_pnl_report(request.app.state.services, period=period)


@router.post("/api/v1/portfolio/pnl-reset")
async def post_portfolio_pnl_reset(
    payload: PnlResetPayload,
    request: Request,
) -> dict[str, Any]:
    if not payload.confirm:
        raise HTTPException(
            status_code=400,
            detail="Confirmation required to archive the current PnL period and start a new baseline.",
        )
    from app.execution.pnl_reporting import reset_pnl_reporting_period

    return reset_pnl_reporting_period(request.app.state.services)


@router.get("/api/v1/portfolio/pnl-snapshots")
async def get_portfolio_pnl_snapshots(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    from app.execution.pnl_reporting import list_pnl_snapshots

    sqlite = request.app.state.services.sqlite
    return {"snapshots": list_pnl_snapshots(sqlite, limit=limit)}


@router.get("/api/v1/portfolio/pnl-snapshots/compare")
async def compare_portfolio_pnl_snapshots(
    request: Request,
    a: str = Query(...),
    b: str = Query(...),
) -> dict[str, Any]:
    from app.execution.pnl_reporting import compare_pnl_snapshots

    res = compare_pnl_snapshots(request.app.state.services.sqlite, a, b)
    if res is None:
        raise HTTPException(status_code=404, detail="One or both PnL snapshots not found.")
    return res


@router.get("/api/v1/portfolio/pnl-snapshots/{snapshot_id}")
async def get_portfolio_pnl_snapshot_detail(
    snapshot_id: str,
    request: Request,
) -> dict[str, Any]:
    from app.execution.pnl_reporting import get_pnl_snapshot

    snap = get_pnl_snapshot(request.app.state.services.sqlite, snapshot_id)
    if snap is None:
        raise HTTPException(status_code=404, detail=f"PnL snapshot '{snapshot_id}' not found.")
    return snap


# --- M21 Self-Learning & Champion/Challenger ---


@router.get("/api/v1/learning/overview")
async def get_learning_overview(request: Request) -> dict[str, Any]:
    return request.app.state.services.learning.overview()


@router.post("/api/v1/learning/evaluate-trades")
async def evaluate_closed_trades(request: Request) -> list[dict[str, Any]]:
    evals = request.app.state.services.learning.evaluate_closed_trades()
    return [e.model_dump() for e in evals]


@router.post("/api/v1/learning/drift-check")
async def run_drift_check(request: Request) -> dict[str, Any]:
    return request.app.state.services.learning.check_drift().model_dump()


@router.post("/api/v1/learning/candidates")
async def register_challenger(
    request: Request, payload: RegisterCandidatePayload
) -> dict[str, Any]:
    return request.app.state.services.learning.register_challenger(payload).model_dump()


@router.post("/api/v1/learning/promote")
async def promote_challenger(request: Request, payload: GovernanceActionPayload) -> dict[str, Any]:
    try:
        res = request.app.state.services.learning.promote_challenger(
            payload.model_id, confirm=payload.confirm, reason=payload.reason
        )
        request.app.state.services.audit.record(
            category="MODEL_GOVERNANCE",
            event_type="CHAMPION_PROMOTED",
            message=f"Promoted {payload.model_id} to CHAMPION",
            details={"model_id": payload.model_id, "operator": payload.operator},
        )
        return res.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/v1/learning/strategies")
async def get_learning_strategies(request: Request) -> dict[str, Any]:
    return {"strategies": request.app.state.services.learning.get_strategy_profiles()}


@router.get("/api/v1/learning/reconciliation")
async def get_learning_reconciliation(request: Request) -> dict[str, Any]:
    return request.app.state.services.learning.get_river_reconciliation()


@router.get("/api/v1/learning/losses")
async def get_learning_losses(request: Request) -> dict[str, Any]:
    services = request.app.state.services
    summary = services.learning.get_loss_lessons_summary()
    return summary


@router.get("/api/v1/learning/shadow")
async def get_learning_shadow(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    recs = request.app.state.services.learning.shadow_tracker.list_records(limit=limit)
    return {
        "total": len(recs),
        "records": [r.model_dump() for r in recs],
    }


@router.post("/api/v1/learning/shadow/evaluate")
async def evaluate_learning_shadow(request: Request) -> dict[str, Any]:
    services = request.app.state.services
    updated = services.learning.shadow_tracker.evaluate_pending_with_candles(services.chart_ta)
    return {"evaluated_count": updated}


@router.get("/api/v1/learning/events")
async def get_learning_events(
    request: Request,
    event_type: str | None = None,
    symbol: str | None = None,
    strategy_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=300),
) -> dict[str, Any]:
    events = request.app.state.services.learning.learning_events
    filtered = [
        e.model_dump()
        for e in events
        if (not event_type or e.event_type == event_type)
        and (not symbol or e.symbol == symbol)
        and (not strategy_id or e.strategy_id == strategy_id)
    ][:limit]
    return {"events": filtered}


class LearningOptimizePayload(BaseModel):
    strategy_id: str = "TF_01"
    symbol: str = "EURUSD"
    timeframe: str = "M15"
    total_trials: int = 12


@router.post("/api/v1/learning/optimize")
async def start_learning_optimization(
    payload: LearningOptimizePayload,
    request: Request,
) -> dict[str, Any]:
    job = await request.app.state.services.learning.start_optimization_job(
        strategy_id=payload.strategy_id,
        symbol=payload.symbol,
        timeframe=payload.timeframe,
        total_trials=payload.total_trials,
    )
    return job.model_dump()


@router.get("/api/v1/learning/optimize")
async def list_learning_optimizations(request: Request) -> dict[str, Any]:
    jobs = request.app.state.services.learning.optimization_jobs.values()
    return {"jobs": [j.model_dump() for j in jobs]}


@router.post("/api/v1/learning/optimize/{job_id}/control")
async def control_learning_optimization(
    job_id: str,
    request: Request,
    action: str = Query(...),
) -> dict[str, Any]:
    job = request.app.state.services.learning.control_optimization_job(job_id, action)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Optimization job '{job_id}' not found.")
    return job.model_dump()


@router.post("/api/v1/learning/control")
async def control_autonomous_learning(
    request: Request,
    action: str = Query(...),
) -> dict[str, Any]:
    return request.app.state.services.learning.control_autonomous_ops(action)


@router.post("/api/v1/learning/rollback")
async def rollback_champion(request: Request, payload: GovernanceActionPayload) -> dict[str, Any]:
    try:
        rb = request.app.state.services.learning.rollback_champion(
            confirm=payload.confirm, reason=payload.reason
        )
        request.app.state.services.audit.record(
            category="MODEL_GOVERNANCE",
            event_type="CHAMPION_ROLLBACK",
            message=f"Rolled back Champion {rb.from_model_id} -> {rb.to_model_id}",
            details=rb.model_dump(),
        )
        return rb.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- M23 Structured Logging & Audit ---


@router.get("/api/v1/logs")
async def query_system_logs(
    request: Request,
    category: str | None = None,
    level: str | None = None,
    symbol: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    return request.app.state.services.audit.query(
        category=category, level=level, symbol=symbol, limit=limit
    )


@router.post("/api/v1/logs/record")
async def record_audit_log(request: Request, payload: RecordLogPayload) -> dict[str, Any]:
    return request.app.state.services.audit.record(
        category=payload.category,
        event_type=payload.event_type,
        message=payload.message,
        level=payload.level,
        symbol=payload.symbol,
        details=payload.details,
    )


# --- M24 Supabase Sync ---


@router.get("/api/v1/sync/status")
async def get_sync_status(request: Request) -> dict[str, Any]:
    return request.app.state.services.sync_worker.status()


@router.post("/api/v1/sync/trigger")
async def trigger_sync(request: Request) -> dict[str, Any]:
    return await request.app.state.services.sync_worker.process_outbox_batch(limit=100)


@router.get("/api/v1/sync/outbox")
async def list_sync_outbox(
    request: Request, limit: int = Query(default=100, ge=1, le=500)
) -> list[dict[str, Any]]:
    return request.app.state.services.sqlite.pending_outbox(limit=limit)

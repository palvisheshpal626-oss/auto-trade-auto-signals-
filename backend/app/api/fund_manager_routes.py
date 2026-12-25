"""API routes for AI Autonomous Fund Manager, Performance Intelligence & Projections."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.core.container import ServiceContainer, get_services
from app.fund_manager.models import (
    PerformanceFilter,
    ProjectionRequest,
    RiskProfileConfig,
    RiskProfileName,
)
from app.fund_manager.performance import build_performance_report, run_profit_projection

router = APIRouter(prefix="/api/v1/fund-manager", tags=["fund-manager"])
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


class ControlPayload(BaseModel):
    action: str  # start | pause | resume | stop | emergency_stop | restart | run_cycle
    mode: str = "AUTONOMOUS_DEMO"  # SCAN_ONLY | SIGNAL_APPROVAL | AUTONOMOUS_DEMO
    confirm_demo: bool = True


class CloseAllPayload(BaseModel):
    confirm: bool = False


class RiskProfilePayload(BaseModel):
    profile: RiskProfileName
    custom: RiskProfileConfig | None = None


class StrategyTogglePayload(BaseModel):
    strategy_id: str
    enabled: bool


def _require_fm(services: ServicesDep) -> Any:
    fm = getattr(services, "fund_manager", None)
    if fm is None:
        raise HTTPException(status_code=503, detail="AutonomousFundManager not initialized")
    return fm


@router.get("/overview")
async def get_fund_manager_overview(services: ServicesDep) -> dict[str, Any]:
    fm = _require_fm(services)
    return fm.get_overview().model_dump(mode="json")


@router.post("/control")
async def control_fund_manager(payload: ControlPayload, services: ServicesDep) -> dict[str, Any]:
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    fm = _require_fm(services)
    act = payload.action.strip().lower()
    if act == "start":
        res = await fm.start_auto(mode=payload.mode, confirm_demo=payload.confirm_demo)
        record_task_event(
            task_id=f"fm-start-{uuid4().hex[:6]}",
            task_type="FUND_MANAGER",
            source_module="FUND_MANAGER",
            action_name=f"FundManager Start ({payload.mode})",
            stage="COMPLETED" if res.get("started") else "REJECTED",
            status="COMPLETED" if res.get("started") else "REJECTED",
            result_summary=f"State: {res.get('state')}, mode: {res.get('operating_mode')}",
            speak_text=(
                f"Autonomous DEMO trading start ho gayi hai. Worker running hai. Market scanner aur opportunity hunter initialize ho rahe hain."
                if res.get("started")
                else f"Fund Manager start nahi ho saka: {res.get('error', 'check status')}."
            ),
            speak_text_en=(
                f"Autonomous Fund Manager started in {payload.mode} mode."
                if res.get("started")
                else f"Fund Manager could not start: {res.get('error', 'check status')}."
            ),
            priority=SpeechPriority.HIGH,
            cooldown_sec=2.0,
        )
        return res
    if act == "pause":
        res = await fm.pause_auto()
        record_task_event(
            task_id=f"fm-pause-{uuid4().hex[:6]}",
            task_type="FUND_MANAGER",
            source_module="FUND_MANAGER",
            action_name="FundManager Pause",
            stage="COMPLETED",
            status="COMPLETED",
            result_summary="FundManager paused.",
            speak_text="Autonomous Fund Manager pause kar diya gaya hai.",
            speak_text_en="Autonomous Fund Manager paused.",
            priority=SpeechPriority.HIGH,
            cooldown_sec=2.0,
        )
        return res
    if act == "resume":
        res = await fm.resume_auto()
        record_task_event(
            task_id=f"fm-resume-{uuid4().hex[:6]}",
            task_type="FUND_MANAGER",
            source_module="FUND_MANAGER",
            action_name="FundManager Resume",
            stage="COMPLETED",
            status="COMPLETED",
            result_summary="FundManager resumed.",
            speak_text="Autonomous Fund Manager resume ho gaya hai.",
            speak_text_en="Autonomous Fund Manager resumed.",
            priority=SpeechPriority.HIGH,
            cooldown_sec=2.0,
        )
        return res
    if act == "stop":
        res = await fm.stop_auto()
        record_task_event(
            task_id=f"fm-stop-{uuid4().hex[:6]}",
            task_type="FUND_MANAGER",
            source_module="FUND_MANAGER",
            action_name="FundManager Stop",
            stage="COMPLETED",
            status="COMPLETED",
            result_summary="FundManager stopped.",
            speak_text="Autonomous Fund Manager stop ho gaya hai.",
            speak_text_en="Autonomous Fund Manager stopped.",
            priority=SpeechPriority.HIGH,
            cooldown_sec=2.0,
        )
        return res
    if act == "emergency_stop":
        res = await fm.emergency_stop()
        record_task_event(
            task_id=f"fm-estop-{uuid4().hex[:6]}",
            task_type="FUND_MANAGER",
            source_module="FUND_MANAGER",
            action_name="FundManager Emergency Stop",
            stage="COMPLETED",
            status="COMPLETED",
            result_summary="Emergency stop activated.",
            speak_text="Emergency stop activate ho gaya hai. Sabhi automated trading turant band kar di gayi hai.",
            speak_text_en="Emergency stop activated. All automated trading has been halted.",
            priority=SpeechPriority.CRITICAL,
            cooldown_sec=0.0,
        )
        return res
    if act == "restart":
        return await fm.restart_engine()
    if act == "run_cycle":
        res = await fm.run_single_cycle(allow_execution=not fm.paused)
        cyc = res.get("cycle", {}) if isinstance(res, dict) else {}
        summary = f"Cycle #{cyc.get('cycle_number', '?')}: {cyc.get('decision', 'DONE')} ({cyc.get('reason', 'completed')})."
        record_task_event(
            task_id=f"fm-cycle-{uuid4().hex[:6]}",
            task_type="FUND_MANAGER",
            source_module="FUND_MANAGER",
            action_name="FundManager Cycle",
            symbol=cyc.get("best_symbol"),
            stage="COMPLETED",
            status="COMPLETED",
            result_summary=summary,
            speak_text=f"Fund Manager cycle complete. Decision: {cyc.get('decision', 'DONE')}. {cyc.get('reason', '')}",
            speak_text_en=summary,
            priority=SpeechPriority.HIGH,
            cooldown_sec=3.0,
        )
        return res
    raise HTTPException(status_code=400, detail=f"Unsupported action: {payload.action}")


@router.post("/close-all")
async def close_all_positions(payload: CloseAllPayload, services: ServicesDep) -> dict[str, Any]:
    fm = _require_fm(services)
    return await fm.close_all_positions(confirm=payload.confirm)


@router.put("/risk-profile")
async def update_risk_profile(payload: RiskProfilePayload, services: ServicesDep) -> dict[str, Any]:
    fm = _require_fm(services)
    cfg = fm.set_risk_profile(payload.profile, payload.custom)
    return {"risk_profile": cfg.model_dump(mode="json")}


@router.get("/strategies")
async def list_fund_manager_strategies(
    services: ServicesDep,
    limit: int = Query(default=60, ge=1, le=240),
) -> dict[str, Any]:
    fm = _require_fm(services)
    ov = fm.get_overview()
    items = fm.allocator.evaluate_portfolio(
        services,
        current_regime=ov.current_regime,
        account_mode=ov.account_mode,
        limit=limit,
    )
    return {"strategies": [i.model_dump(mode="json") for i in items]}


@router.put("/strategy-toggle")
async def toggle_fund_manager_strategy(
    payload: StrategyTogglePayload, services: ServicesDep
) -> dict[str, Any]:
    fm = _require_fm(services)
    fm.allocator.toggle_strategy(payload.strategy_id, payload.enabled)
    fm._record_decision(
        "STRATEGY_TOGGLE",
        f"Strategy {payload.strategy_id} enabled={payload.enabled}",
        strategy_id=payload.strategy_id,
    )
    return {"strategy_id": payload.strategy_id, "enabled": payload.enabled}


@router.get("/performance")
async def get_performance_intelligence(
    services: ServicesDep,
    period: str = Query(default="all"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    category: str | None = Query(default=None),
    symbol: str | None = Query(default=None),
    timeframe: str | None = Query(default=None),
    strategy: str | None = Query(default=None),
    regime: str | None = Query(default=None),
    account_mode: str = Query(default="MT5_DEMO"),
) -> dict[str, Any]:
    _require_fm(services)
    flt = PerformanceFilter(
        period=period,
        start_date=start_date,
        end_date=end_date,
        category=category,
        symbol=symbol,
        timeframe=timeframe,
        strategy=strategy,
        regime=regime,
        account_mode=account_mode,
    )
    rep = build_performance_report(services, flt)
    return rep.model_dump(mode="json")


@router.post("/projections")
async def calculate_projections(
    payload: ProjectionRequest, services: ServicesDep
) -> dict[str, Any]:
    _require_fm(services)
    rep = run_profit_projection(services, payload)
    return rep.model_dump(mode="json")


@router.get("/signals")
async def list_internal_signals(
    services: ServicesDep, limit: int = Query(default=40, ge=1, le=100)
) -> dict[str, Any]:
    fm = _require_fm(services)
    return {
        "signals": [s.model_dump(mode="json") for s in fm.internal_signals[:limit]],
        "total": len(fm.internal_signals),
    }


@router.get("/live-readiness")
async def get_live_readiness(services: ServicesDep) -> dict[str, Any]:
    fm = _require_fm(services)
    return fm.get_live_readiness().model_dump(mode="json")

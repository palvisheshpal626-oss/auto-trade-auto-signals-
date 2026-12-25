"""FastAPI endpoints for Full Autonomous Mode Master Controller."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.core.container import ServiceContainer, get_services

router = APIRouter(prefix="/api/v1/autonomous", tags=["Full Autonomous Mode"])
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


class AutonomousControlPayload(BaseModel):
    action: str  # start | pause | resume | stop | emergency_stop
    confirm: bool = False
    reason: str = "Operator control"


def _require_ctrl(services: ServicesDep) -> Any:
    ctrl = getattr(services, "autonomous_controller", None)
    if ctrl is None:
        raise HTTPException(status_code=503, detail="AutonomousMasterController not initialized")
    return ctrl


@router.get("/status")
async def get_autonomous_status(services: ServicesDep) -> dict[str, Any]:
    return _require_ctrl(services).get_status()


@router.post("/control")
async def control_autonomous_mode(
    payload: AutonomousControlPayload,
    services: ServicesDep,
) -> dict[str, Any]:
    ctrl = _require_ctrl(services)
    act = payload.action.strip().lower()
    try:
        if act == "start":
            return await ctrl.start()
        if act == "pause":
            return await ctrl.pause()
        if act == "resume":
            return await ctrl.resume()
        if act == "stop":
            return await ctrl.stop()
        if act == "emergency_stop":
            return await ctrl.emergency_stop(confirm=payload.confirm, reason=payload.reason)
        raise HTTPException(status_code=400, detail=f"Unsupported action: {payload.action}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/sessions")
async def get_autonomous_sessions(
    services: ServicesDep,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    return {"sessions": _require_ctrl(services).get_sessions(limit=limit)}


@router.get("/events")
async def get_autonomous_events(
    services: ServicesDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    return {"events": _require_ctrl(services).get_events(limit=limit)}


@router.get("/forward-monitor")
async def get_forward_monitor(services: ServicesDep) -> dict[str, Any]:
    from app.autonomous.forward_monitor import ForwardTestMonitor

    mon = getattr(services, "forward_monitor", None)
    if mon is None:
        mon = ForwardTestMonitor(sqlite_store=getattr(services, "sqlite", None))
    return mon.evaluate_live_from_services(services)


@router.get("/forex-scanner")
async def get_multi_pair_forex_scanner(services: ServicesDep) -> dict[str, Any]:
    from app.autonomous.forex_scanner import MultiPairForexScanner

    scanner = MultiPairForexScanner()
    exe = getattr(services, "execution", None)
    mt5_svc = getattr(exe, "mt5", None) if exe is not None else None
    return scanner.scan_live_pairs(mt5_svc)

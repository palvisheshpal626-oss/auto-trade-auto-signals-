"""FastAPI routes for M18 Independent Risk Management Engine."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.risk.engine import IndependentRiskEngine
from app.risk.models import (
    KillSwitchActionRequest,
    MoneyManagementSettings,
    MoneySLTPPreviewRequest,
    RiskSettings,
    RiskValidationRequest,
)

router = APIRouter(prefix="/api/v1/risk", tags=["M18 Independent Risk Engine"])


def _risk(request: Request) -> IndependentRiskEngine:
    return request.app.state.services.risk_engine


@router.get("/overview")
async def get_risk_overview(request: Request) -> dict[str, Any]:
    return _risk(request).get_overview()


@router.get("/settings")
async def get_risk_settings(request: Request) -> dict[str, Any]:
    return _risk(request).settings.model_dump()


@router.put("/settings")
async def update_risk_settings(request: Request, payload: RiskSettings) -> dict[str, Any]:
    return _risk(request).update_settings(payload).model_dump()


@router.get("/money-management")
async def get_money_management_settings(request: Request) -> dict[str, Any]:
    return _risk(request).money_settings.model_dump()


@router.put("/money-management")
async def update_money_management_settings(
    request: Request, payload: MoneyManagementSettings
) -> dict[str, Any]:
    return _risk(request).update_money_settings(payload).model_dump()


@router.post("/money-management/preview")
async def preview_money_management_sltp(
    request: Request, payload: MoneySLTPPreviewRequest
) -> dict[str, Any]:
    try:
        return _risk(request).preview_money_sltp(payload).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/rules")
async def list_risk_rules(request: Request) -> list[dict[str, Any]]:
    return [r.model_dump() for r in _risk(request).rule_states.values()]


@router.get("/rules/{rule_id}")
async def get_risk_rule(request: Request, rule_id: str) -> dict[str, Any]:
    rule = _risk(request).rule_states.get(rule_id.upper())
    if rule is None:
        raise HTTPException(status_code=404, detail=f"Risk rule '{rule_id}' not found.")
    return rule.model_dump()


@router.post("/validate")
async def validate_trade_intent(request: Request, payload: RiskValidationRequest) -> dict[str, Any]:
    return _risk(request).validate_trade_intent(payload).model_dump()


@router.get("/approvals")
async def list_risk_approvals(
    request: Request, limit: int = Query(default=100, ge=1, le=500)
) -> list[dict[str, Any]]:
    items = sorted(
        _risk(request).approvals.values(),
        key=lambda a: a.approved_at_utc,
        reverse=True,
    )
    return [a.model_dump() for a in items[:limit]]


@router.get("/rejections")
async def list_risk_rejections(
    request: Request, limit: int = Query(default=100, ge=1, le=500)
) -> list[dict[str, Any]]:
    return [r.model_dump() for r in _risk(request).rejections[:limit]]


@router.get("/exposure")
async def get_risk_exposure(request: Request) -> dict[str, Any]:
    return _risk(request).get_overview()["exposure"]


@router.get("/drawdown")
async def get_risk_drawdown(request: Request) -> dict[str, Any]:
    return _risk(request).drawdown.model_dump()


@router.get("/positions")
async def get_risk_monitored_positions(request: Request) -> list[dict[str, Any]]:
    ov = _risk(request).get_overview()
    acct = ov.get("account") or {}
    return list(acct.get("open_positions", []))


@router.get("/kill-switch")
async def get_kill_switch_state(request: Request) -> dict[str, Any]:
    return _risk(request).kill_switch.model_dump()


@router.post("/kill-switch/activate")
async def activate_kill_switch(
    request: Request, payload: KillSwitchActionRequest
) -> dict[str, Any]:
    return _risk(request).activate_kill_switch(payload)


@router.post("/kill-switch/reset")
async def reset_kill_switch(request: Request, payload: KillSwitchActionRequest) -> dict[str, Any]:
    try:
        return _risk(request).reset_kill_switch(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/news-lockouts")
async def get_news_lockouts(request: Request, symbol: str | None = None) -> list[dict[str, Any]]:
    flags = _risk(request).news_macro.calendar.compute_lockout_flags(symbol=symbol)
    return [f.model_dump() for f in flags]


@router.get("/audit")
async def get_risk_audit_logs(
    request: Request, limit: int = Query(default=100, ge=1, le=500)
) -> list[dict[str, Any]]:
    return _risk(request).audit_logs[:limit]


@router.get("/health")
async def get_risk_health(request: Request) -> dict[str, Any]:
    eng = _risk(request)
    return {
        "status": "EMERGENCY_STOP" if eng.kill_switch.global_emergency_stop else "ACTIVE",
        "rules_registered": len(eng.rule_states),
        "live_trading_enabled": False,
        "fail_closed": True,
    }


@router.get("/authority")
async def get_authoritative_risk(request: Request) -> dict[str, Any]:
    services = request.app.state.services
    ra = getattr(services, "risk_authority", None)
    if ra is None:
        raise HTTPException(status_code=503, detail="AuthoritativeRiskManager not initialized")
    fm = getattr(services, "fund_manager", None)
    ov = fm.get_overview() if fm is not None else None
    ledger = (
        ov.diagnostics.get("daily_ledger")
        if ov
        else (ra.ledger.model_dump(mode="json") if ra.ledger else None)
    )
    return {
        "config": ra.config.model_dump(mode="json"),
        "daily_ledger": ledger,
        "audit_log": ra.audit_log[:20],
    }


@router.put("/authority")
async def update_authoritative_risk(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    services = request.app.state.services
    ra = getattr(services, "risk_authority", None)
    if ra is None:
        raise HTTPException(status_code=503, detail="AuthoritativeRiskManager not initialized")
    try:
        reason = str(payload.pop("change_reason", "User updated authoritative risk settings"))
        updated_by = str(payload.pop("updated_by", "OPERATOR"))
        cfg = ra.update_config(payload, updated_by=updated_by, reason=reason)
        if hasattr(services, "sync_authoritative_risk"):
            services.sync_authoritative_risk()
        return {"config": cfg.model_dump(mode="json"), "synced": True}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/authority/review-reset")
async def review_reset_authoritative_lock(
    request: Request, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    services = request.app.state.services
    ra = getattr(services, "risk_authority", None)
    if ra is None:
        raise HTTPException(status_code=503, detail="AuthoritativeRiskManager not initialized")
    try:
        reason = str((payload or {}).get("reason", "Explicit operator review"))
        ledger = ra.reset_overall_or_consecutive_lock(reason=reason)
        return {"ledger": ledger.model_dump(mode="json") if ledger else None}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/trade-preview")
async def preview_trade_risk(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    services = request.app.state.services
    ra = getattr(services, "risk_authority", None)
    eng = _risk(request)
    symbol = str(payload.get("symbol", "EURUSD")).upper()
    direction = str(payload.get("direction", "BUY")).upper()
    entry = float(payload.get("entry_price") or 0.0)
    sl = float(payload.get("stop_loss") or 0.0)
    tp = float(payload.get("take_profit") or 0.0)
    if entry <= 0 or sl <= 0:
        raise HTTPException(status_code=400, detail="entry_price and stop_loss must be > 0")

    from app.risk.models import RiskValidationRequest

    req = RiskValidationRequest(
        trade_intent_id=str(payload.get("trade_intent_id", "preview")),
        symbol=symbol,
        asset_class=str(payload.get("asset_class", "FOREX")),
        timeframe=str(payload.get("timeframe", "M15")),
        direction=direction,
        entry_price=entry,
        stop_loss=sl,
        take_profit=tp if tp > 0 else None,
        strategy_id=str(payload.get("strategy_id", "PREVIEW")),
        account_context="MT5_DEMO",
        max_risk_pct_override=ra.config.max_risk_per_trade_pct if ra else None,
    )
    dec = eng.validate_trade_intent(req)
    ledger = ra.ledger.model_dump(mode="json") if (ra and ra.ledger) else {}
    if not dec.approved or dec.approved_order is None:
        return {
            "approved": False,
            "rejection": dec.rejection.model_dump(mode="json") if dec.rejection else None,
            "daily_ledger": ledger,
        }
    ao = dec.approved_order
    rr = round(abs(tp - entry) / max(abs(entry - sl), 1e-9), 2) if tp > 0 else 0.0
    return {
        "approved": True,
        "symbol": symbol,
        "direction": direction,
        "entry_price": ao.entry_price,
        "stop_loss": ao.stop_loss,
        "take_profit": ao.take_profit,
        "lot_size": ao.approved_volume,
        "monetary_risk_usd": ao.monetary_risk_amount,
        "risk_pct": ao.risk_pct,
        "expected_reward_usd": round(ao.monetary_risk_amount * rr, 2) if rr > 0 else 0.0,
        "expected_rr": rr,
        "estimated_margin_usd": ao.estimated_margin,
        "daily_risk_budget_remaining_usd": ledger.get("remaining_daily_risk_usd"),
        "daily_loss_remaining_usd": ledger.get("remaining_daily_loss_usd"),
        "daily_profit_target_remaining_usd": ledger.get("remaining_profit_target_usd"),
        "config_version": ra.config.config_version if ra else 1,
    }

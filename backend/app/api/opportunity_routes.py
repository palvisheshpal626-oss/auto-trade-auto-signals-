"""FastAPI routes for the Global Best Trade Opportunity Engine."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.core.container import ServiceContainer, get_services
from app.opportunities.models import ScoringWeights

router = APIRouter(prefix="/api/v1/opportunities", tags=["Global Opportunities"])
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


class DemoOrderPayload(BaseModel):
    confirm: bool = False


@router.get("/unified-signals")
async def list_unified_signals(
    services: ServicesDep,
    market: str | None = None,
    direction: str | None = None,
    state: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    """Unified multi-market lifecycle signals (shared by Best Trade Opportunity & Autonomous)."""
    se = getattr(services, "signal_engine", None)
    if se is None:
        return {"count": 0, "signals": []}
    rows = se.list_signals(market=market, direction=direction, state=state, limit=limit)
    return {
        "count": len(rows),
        "demo_approved_count": sum(1 for r in rows if r.get("lifecycle_state") == "APPROVED" and r.get("execution_eligible")),
        "signals": rows,
    }


@router.post("/unified-signals/generate")
async def generate_unified_signals(
    services: ServicesDep,
    run_pattern_scan: bool = Query(default=True),
) -> dict[str, Any]:
    """Run unified signal generation across Crypto Spot/Futures, Forex & MT5."""
    se = getattr(services, "signal_engine", None)
    if se is None:
        raise HTTPException(status_code=503, detail="UnifiedSignalLifecycleEngine not initialized")
    res = await se.generate_from_multi_market(run_pattern_scan=run_pattern_scan)
    return {**res, "signals": se.list_signals(limit=50)}


@router.get("/unified-signals/{signal_id}/lifecycle")
async def get_unified_signal_lifecycle(signal_id: str, services: ServicesDep) -> dict[str, Any]:
    se = getattr(services, "signal_engine", None)
    if se is None:
        raise HTTPException(status_code=503, detail="UnifiedSignalLifecycleEngine not initialized")
    res = se.get_lifecycle(signal_id)
    if res is None:
        raise HTTPException(status_code=404, detail=f"Signal '{signal_id}' not found")
    return res


@router.get("/latest")
async def get_latest_opportunities(
    services: ServicesDep,
    market: str = Query(default="ALL", description="CRYPTO_FUTURES | FOREX_MT5 | ALL"),
    include_history: bool = Query(default=False),
) -> dict[str, Any]:
    if services.opportunities is None:
        raise HTTPException(status_code=503, detail="GlobalOpportunityEngine not initialized")
    from app.opportunities.crypto_futures_adapter import normalize_market_filter

    norm = normalize_market_filter(market)
    if norm == "CRYPTO_FUTURES":
        return services.opportunities.get_market_scan_view("CRYPTO_FUTURES", include_crypto_history=include_history)
    if services.opportunities.latest_scan is None and norm in ("FOREX_MT5", "ALL"):
        if not (getattr(services.opportunities, "_scan_lock", None) is not None and services.opportunities._scan_lock.locked()):
            await services.opportunities.scan_all_markets(max_candidates=10, refresh_scanner=False)
    return services.opportunities.get_market_scan_view(norm, include_crypto_history=include_history)


@router.get("/crypto-futures")
async def get_crypto_futures_opportunities(
    services: ServicesDep,
    include_history: bool = Query(default=True),
    limit_signals: int = Query(default=500, ge=10, le=1000),
) -> dict[str, Any]:
    """Authoritative Binance USD-M USDT Perpetual opportunity view (SHADOW / DATA_ONLY)."""
    from app.opportunities.crypto_futures_adapter import build_crypto_futures_opportunity_view

    opp_eng = getattr(services, "opportunities", None)
    min_rr = float(opp_eng.min_rr) if opp_eng is not None else 1.3
    min_cal_p = (
        float(opp_eng.hunter_config.min_calibrated_win_probability)
        if (opp_eng is not None and getattr(opp_eng, "hunter_config", None) is not None)
        else 0.80
    )
    return build_crypto_futures_opportunity_view(
        services,
        limit_signals=limit_signals,
        min_rr=min_rr,
        min_calibrated_prob=min_cal_p,
        include_history=include_history,
    )


@router.post("/scan")
async def trigger_global_scan(
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
    max_candidates: int = Query(default=100, ge=5, le=2000),
) -> dict[str, Any]:
    if services.opportunities is None:
        raise HTTPException(status_code=503, detail="GlobalOpportunityEngine not initialized")
    from app.voice.speech_queue import SpeechPriority, record_task_event

    tf = timeframe.upper()
    res = await services.opportunities.scan_all_markets(
        primary_timeframe=tf,
        max_candidates=max_candidates,
        refresh_scanner=True,
    )
    best = res.best_opportunity
    if best is not None:
        sig = getattr(best.signal_class, "value", str(best.signal_class))
        summary = f"Scanned {res.total_scanned}/{res.total_discovered} markets: {res.eligible_count} eligible. Best: {best.symbol} {sig} (score {best.score:.1f})."
        speak_hi = f"Global market scan complete. {res.total_scanned} markets scan hue, {res.eligible_count} eligible setups mile. Best opportunity {best.symbol} {sig} hai, score {best.score:.1f}."
    else:
        summary = f"Scanned {res.total_scanned}/{res.total_discovered} markets: {res.eligible_count} eligible, NO TRADE setup qualified."
        speak_hi = f"Global market scan complete. {res.total_scanned} markets check hue, koi high-confidence setup qualify nahi hua, status NO TRADE hai."
    record_task_event(
        task_id=f"scan-{res.scan_id}",
        task_type="SCAN",
        source_module="M02/HUNTER",
        action_name=f"Global Market Scan ({tf})",
        symbol=best.symbol if best else None,
        timeframe=tf,
        stage="COMPLETED",
        status="COMPLETED",
        result_summary=summary,
        speak_text=speak_hi,
        speak_text_en=summary,
        priority=SpeechPriority.HIGH,
        cooldown_sec=3.0,
    )
    return res.model_dump(mode="json")


@router.get("/performance")
async def get_opportunity_performance(services: ServicesDep) -> dict[str, Any]:
    if services.opportunities is None:
        raise HTTPException(status_code=503, detail="GlobalOpportunityEngine not initialized")
    return services.opportunities.get_performance_report()


@router.get("/history")
async def get_scan_history(services: ServicesDep) -> dict[str, Any]:
    if services.opportunities is None:
        raise HTTPException(status_code=503, detail="GlobalOpportunityEngine not initialized")
    return {
        "scans": [
            {
                "scan_id": s.scan_id,
                "timestamp_utc": s.timestamp_utc.isoformat(),
                "completed_at_utc": s.completed_at_utc.isoformat() if s.completed_at_utc else None,
                "total_discovered": s.total_discovered,
                "total_scanned": s.total_scanned,
                "eligible_count": s.eligible_count,
                "rejected_count": s.rejected_count,
                "best_symbol": s.best_opportunity.symbol if s.best_opportunity else None,
                "best_signal": s.best_opportunity.signal_class.value
                if s.best_opportunity
                else "NO TRADE",
                "best_score": s.best_opportunity.score if s.best_opportunity else None,
            }
            for s in services.opportunities.scan_history
        ]
    }


@router.get("/scan/{scan_id}")
async def get_scan_by_id(scan_id: str, services: ServicesDep) -> dict[str, Any]:
    if services.opportunities is None:
        raise HTTPException(status_code=503, detail="GlobalOpportunityEngine not initialized")
    for s in services.opportunities.scan_history:
        if s.scan_id == scan_id:
            return s.model_dump(mode="json")
    raise HTTPException(status_code=404, detail=f"Scan '{scan_id}' not found")


@router.put("/weights")
async def update_opportunity_weights(
    payload: ScoringWeights, services: ServicesDep
) -> dict[str, Any]:
    if services.opportunities is None:
        raise HTTPException(status_code=503, detail="GlobalOpportunityEngine not initialized")
    services.opportunities.weights = payload
    return payload.model_dump(mode="json")


@router.post("/best/prepare-demo-order")
async def prepare_best_demo_order(
    payload: DemoOrderPayload, services: ServicesDep
) -> dict[str, Any]:
    """Validate Best Opportunity through M18 Risk Firewall (MT5_DEMO only)."""
    if services.opportunities is None:
        raise HTTPException(status_code=503, detail="GlobalOpportunityEngine not initialized")
    scan = services.opportunities.latest_scan
    if scan is None or scan.best_opportunity is None:
        raise HTTPException(
            status_code=400, detail="NO TRADE: No eligible best opportunity available."
        )
    best = scan.best_opportunity
    # Phase 18.1 execution safety: NEVER route Crypto Futures / SHADOW / DATA_ONLY into MT5 execution!
    best_market = str(getattr(best, "market", "") or getattr(best, "category", "")).upper()
    best_provider = str(getattr(best, "provider", "") or "").lower()
    best_source_mode = str(getattr(best, "source_mode", "") or "").upper()
    best_cap = str(getattr(best, "adapter_capability", "") or "").upper()
    if (
        best_market == "CRYPTO_FUTURES"
        or best_provider == "binance_futures_public"
        or best_source_mode == "SHADOW"
        or best_cap == "DATA_ONLY"
    ):
        raise HTTPException(
            status_code=403,
            detail="Crypto Futures SHADOW/DATA_ONLY opportunities cannot be routed to MT5 execution or lot sizing.",
        )
    exe = services.execution
    if exe.settings.execution_mode.value == "MT5_LIVE":
        raise HTTPException(status_code=403, detail="Live autonomous execution is disabled.")

    opp_eng = services.opportunities
    if getattr(opp_eng, "hunter_config", None) is not None and opp_eng.hunter_config.hunter_enabled:
        from app.opportunities.hunter import evaluate_80pct_gate

        gate_res = evaluate_80pct_gate(best.model_dump(mode="json"), opp_eng.hunter_config)
        if not gate_res.passed:
            return {
                "approved": False,
                "executed": False,
                "symbol": best.symbol,
                "blocking_rule_id": "HUNTER_80PCT_GATE_BLOCKED",
                "audit_code": gate_res.decision,
                "failing_module": "OpportunityHunter80PctGate",
                "reasons": gate_res.gate_failures,
                "corrective_action": f"Wait for a candidate satisfying >= {opp_eng.hunter_config.min_calibrated_win_probability*100:.0f}% calibrated win probability, positive ENV, and regime compatibility.",
            }

    best_q_status = str(getattr(best, "qualification_status", "QUALIFIED_OPPORTUNITY")).upper()
    if best_q_status != "QUALIFIED_OPPORTUNITY":
        raise HTTPException(
            status_code=400,
            detail=f"Candidate {best.symbol} has qualification_status={best_q_status} and cannot be prepared for execution.",
        )

    from app.risk.models import RiskValidationRequest

    ra = getattr(services, "risk_authority", None)
    if ra is not None and ra.ledger is not None and str(ra.ledger.lock_state) != "UNLOCKED":
        reason_txt = ra.ledger.lock_reason or str(ra.ledger.lock_state)
        return {
            "approved": False,
            "executed": False,
            "symbol": best.symbol,
            "blocking_rule_id": ra.ledger.lock_state.value,
            "failing_module": "AuthoritativeRiskManager",
            "reasons": [reason_txt],
            "corrective_action": "Wait for next trading day reset or review lock in /risk.",
        }

    tick = exe.mt5.symbol_info_tick(best.symbol)
    raw_ts = tick.get("time_utc") if isinstance(tick, dict) else getattr(tick, "time_utc", None)
    q_ts = raw_ts.isoformat() if hasattr(raw_ts, "isoformat") else (str(raw_ts) if raw_ts else None)
    bid_v = tick.get("bid") if isinstance(tick, dict) else getattr(tick, "bid", None)
    ask_v = tick.get("ask") if isinstance(tick, dict) else getattr(tick, "ask", None)
    req = RiskValidationRequest(
        trade_intent_id=f"opp-{scan.scan_id}",
        symbol=best.symbol,
        direction=best.direction,
        entry_price=best.entry_price or 0.0,
        stop_loss=best.stop_loss or 0.0,
        take_profit=best.take_profit_1 or 0.0,
        strategy_id=best.selected_strategy,
        timeframe=best.timeframe,
        asset_class=best.category,
        account_context=exe.settings.execution_mode.value,
        bid=float(bid_v) if bid_v else None,
        ask=float(ask_v) if ask_v else None,
        quote_timestamp_utc=q_ts,
        max_risk_pct_override=ra.config.max_risk_per_trade_pct if ra is not None else None,
    )
    decision = exe.risk_engine.validate_trade_intent(req)
    rej_obj = getattr(decision, "rejection", None)
    rej_reasons: list[str] = []
    if rej_obj is not None:
        if getattr(rej_obj, "reason", None):
            rej_reasons.append(str(rej_obj.reason))
        rej_reasons.extend(list(getattr(rej_obj, "reasons", None) or []))
    best.m18_status = "APPROVED" if decision.approved else "REJECTED"
    best.m18_reasons = rej_reasons
    if not decision.approved or decision.approved_order is None:
        from uuid import uuid4
        from app.voice.speech_queue import SpeechPriority, record_task_event

        if not rej_reasons:
            rej_reasons = ["M18 Risk Firewall rejected trade (no reason provided)."]
        reason_str = "; ".join(rej_reasons[:2])
        record_task_event(
            task_id=f"m18-rej-{best.symbol}-{uuid4().hex[:6]}",
            task_type="RISK_ENGINE",
            source_module="M18",
            action_name=f"M18 Risk Check {best.symbol}",
            symbol=best.symbol,
            timeframe=best.timeframe,
            stage="REJECTED",
            status="REJECTED",
            result_summary=reason_str,
            error_reason=reason_str,
            speak_text=f"{best.symbol} trade M18 Risk Engine ne reject kiya: {reason_str}.",
            speak_text_en=f"{best.symbol} trade rejected by M18 Risk Engine: {reason_str}.",
            priority=SpeechPriority.HIGH,
            cooldown_sec=3.0,
        )
        return {
            "approved": False,
            "executed": False,
            "symbol": best.symbol,
            "blocking_rule_id": getattr(rej_obj, "blocking_rule_id", "M18_REJECTED"),
            "audit_code": getattr(rej_obj, "audit_code", "M18_REJECTED"),
            "failing_module": "M18 IndependentRiskEngine",
            "reasons": rej_reasons,
            "corrective_action": "Inspect M18 Risk rule evaluation and /risk daily limits.",
        }
    if not payload.confirm:
        ledger_d = ra.ledger.model_dump(mode="json") if (ra and ra.ledger) else {}
        return {
            "approved": True,
            "executed": False,
            "preview": {
                "symbol": best.symbol,
                "direction": best.direction,
                "entry_price": decision.approved_order.entry_price,
                "stop_loss": decision.approved_order.stop_loss,
                "take_profit_1": decision.approved_order.take_profit,
                "lots": decision.approved_order.approved_volume,
                "monetary_risk_usd": decision.approved_order.monetary_risk_amount,
                "risk_pct": decision.approved_order.risk_pct,
                "estimated_margin_usd": decision.approved_order.estimated_margin,
                "risk_reward": best.risk_reward,
                "mode": exe.settings.execution_mode.value,
                "approval_id": decision.approved_order.approval_id,
                "daily_loss_remaining_usd": ledger_d.get("remaining_daily_loss_usd"),
                "daily_profit_target_remaining_usd": ledger_d.get("remaining_profit_target_usd"),
            },
        }
    order = await exe.execute_by_approval_id(decision.approved_order.approval_id)
    order_status = getattr(
        getattr(order, "status", None), "value", str(getattr(order, "status", ""))
    )
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    if order_status not in ("FILLED", "PARTIAL_FILL"):
        err_msg = str(getattr(order, "broker_comment", None) or f"Broker order status: {order_status}")
        record_task_event(
            task_id=f"exec-fail-{best.symbol}-{uuid4().hex[:6]}",
            task_type="EXECUTION",
            source_module="M19",
            action_name=f"Execute {best.direction} {best.symbol}",
            symbol=best.symbol,
            timeframe=best.timeframe,
            stage="FAILED",
            status="FAILED",
            result_summary=err_msg,
            error_reason=err_msg,
            speak_text=f"{best.symbol} {best.direction} order execute nahi ho saka: {err_msg}.",
            speak_text_en=f"{best.symbol} {best.direction} execution failed: {err_msg}.",
            priority=SpeechPriority.HIGH,
            cooldown_sec=2.0,
        )
        return {
            "approved": True,
            "executed": False,
            "symbol": best.symbol,
            "failing_module": "M19 MT5ExecutionEngine",
            "retcode": getattr(order, "retcode", None),
            "reasons": [err_msg],
            "order": order.model_dump(mode="json"),
        }
    tkt = getattr(order, "ticket", None) or getattr(order, "order_ticket", None)
    record_task_event(
        task_id=f"exec-ok-{best.symbol}-{uuid4().hex[:6]}",
        task_type="EXECUTION",
        source_module="M19",
        action_name=f"Execute {best.direction} {best.symbol}",
        symbol=best.symbol,
        timeframe=best.timeframe,
        ticket=int(tkt) if tkt else None,
        stage="COMPLETED",
        status="COMPLETED",
        result_summary=f"Filled {best.direction} {decision.approved_order.approved_volume} lot {best.symbol} at {decision.approved_order.entry_price}.",
        speak_text=f"{best.symbol} {best.direction} DEMO trade execute ho gaya hai, {decision.approved_order.approved_volume} lot.",
        speak_text_en=f"{best.symbol} {best.direction} DEMO trade executed, {decision.approved_order.approved_volume} lot.",
        priority=SpeechPriority.HIGH,
        cooldown_sec=2.0,
    )
    return {"approved": True, "executed": True, "order": order.model_dump(mode="json")}


def _require_opp(services: ServicesDep) -> Any:
    if services.opportunities is None:
        raise HTTPException(status_code=503, detail="GlobalOpportunityEngine not initialized")
    return services.opportunities


@router.get("/hunter/status")
async def get_hunter_status(services: ServicesDep) -> dict[str, Any]:
    eng = _require_opp(services)
    if not eng.hunter_gate_evaluations and eng.latest_scan is not None:
        eng.evaluate_hunter_candidates()
    return eng.get_hunter_status()


@router.put("/hunter/config")
async def update_hunter_config(
    payload: dict[str, Any],
    services: ServicesDep,
) -> dict[str, Any]:
    eng = _require_opp(services)
    try:
        eng.save_hunter_config(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    eng.evaluate_hunter_candidates()
    return eng.get_hunter_status()


@router.post("/hunter/toggle")
async def toggle_hunter(
    services: ServicesDep,
    enabled: bool = Query(default=True),
) -> dict[str, Any]:
    eng = _require_opp(services)
    return eng.save_hunter_config({"hunter_enabled": enabled})

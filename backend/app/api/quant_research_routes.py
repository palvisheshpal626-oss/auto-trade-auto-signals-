"""API routes for Quantitative Research, Edge Discovery, Purged CV, Portfolio Opt & Risk-of-Ruin."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.core.container import ServiceContainer, get_services
from app.quant_research.models import (
    AdaptiveSizingRequest,
    EdgeDiscoveryRequest,
    PurgedCVRequest,
    RiskOfRuinRequest,
)

router = APIRouter(prefix="/api/v1/quant", tags=["quant-research"])
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


class RevalidatePayload(BaseModel):
    strategy_id: str


class ShadowTournamentPayload(BaseModel):
    symbol: str = "EURUSD"
    timeframe: str = "M15"
    strategy_ids: list[str] | None = None


def _require_qr(services: ServicesDep) -> Any:
    qr = getattr(services, "quant_research", None)
    if qr is None:
        raise HTTPException(status_code=503, detail="QuantResearchEngine not initialized")
    return qr


@router.get("/dashboard")
async def get_quant_dashboard(services: ServicesDep) -> dict[str, Any]:
    return _require_qr(services).build_dashboard_summary()


@router.post("/edge-discovery")
async def run_edge_discovery(
    payload: EdgeDiscoveryRequest, services: ServicesDep
) -> dict[str, Any]:
    return _require_qr(services).run_edge_discovery(payload).model_dump(mode="json")


@router.post("/purged-cv")
async def run_purged_cv(payload: PurgedCVRequest, services: ServicesDep) -> dict[str, Any]:
    return _require_qr(services).run_purged_cv(payload).model_dump(mode="json")


@router.get("/portfolio-optimizer")
async def get_portfolio_optimization(
    services: ServicesDep, method: str = Query(default="CAPPED_EQUAL_RISK")
) -> dict[str, Any]:
    return (
        _require_qr(services).optimize_portfolio(allocation_method=method).model_dump(mode="json")
    )


@router.get("/execution-intelligence")
async def get_execution_intelligence(
    services: ServicesDep, account_mode: str = Query(default="MT5_DEMO")
) -> dict[str, Any]:
    return _require_qr(services).build_execution_intelligence(account_mode).model_dump(mode="json")


@router.post("/risk-of-ruin")
async def run_risk_of_ruin(payload: RiskOfRuinRequest, services: ServicesDep) -> dict[str, Any]:
    return _require_qr(services).run_risk_of_ruin(payload).model_dump(mode="json")


@router.get("/drift-status")
async def get_drift_status(
    services: ServicesDep, account_mode: str = Query(default="MT5_DEMO")
) -> dict[str, Any]:
    return _require_qr(services).evaluate_drift(account_mode).model_dump(mode="json")


@router.post("/revalidate-strategy")
async def revalidate_strategy(payload: RevalidatePayload, services: ServicesDep) -> dict[str, Any]:
    ok = _require_qr(services).revalidate_strategy(payload.strategy_id)
    return {"strategy_id": payload.strategy_id, "reactivated": ok}


@router.post("/shadow-tournament")
async def run_shadow_tournament(
    payload: ShadowTournamentPayload, services: ServicesDep
) -> dict[str, Any]:
    return (
        _require_qr(services)
        .run_shadow_tournament(payload.symbol, payload.timeframe, payload.strategy_ids)
        .model_dump(mode="json")
    )


@router.get("/session-intelligence")
async def get_session_intelligence(
    services: ServicesDep, account_mode: str = Query(default="MT5_DEMO")
) -> dict[str, Any]:
    return _require_qr(services).build_session_intelligence(account_mode)


@router.post("/adaptive-sizing")
async def compute_adaptive_sizing(
    payload: AdaptiveSizingRequest, services: ServicesDep
) -> dict[str, Any]:
    return _require_qr(services).compute_adaptive_size(payload).model_dump(mode="json")


@router.get("/trade-attribution")
async def get_trade_attribution(
    services: ServicesDep, account_mode: str = Query(default="MT5_DEMO")
) -> dict[str, Any]:
    items = _require_qr(services).build_trade_attribution(account_mode)
    return {"attributions": [i.model_dump(mode="json") for i in items]}


@router.get("/loss-analysis")
async def get_loss_analysis(
    services: ServicesDep, account_mode: str = Query(default="MT5_DEMO")
) -> dict[str, Any]:
    from app.quant_research.loss_analyzer import build_loss_analysis_report

    ra = getattr(services, "risk_authority", None)
    cap = 400.0
    if ra is not None and ra.ledger is not None and ra.ledger.current_equity > 0:
        cap = ra.ledger.current_equity * (ra.config.max_risk_per_trade_pct / 100.0)
    return build_loss_analysis_report(
        services, account_mode=account_mode, conservative_risk_cap_usd=cap
    ).model_dump(mode="json")


@router.get("/data-quality/{symbol}")
async def get_data_quality(
    symbol: str,
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
    count: int = Query(default=300, ge=60, le=2000),
) -> dict[str, Any]:
    return _require_qr(services).audit_market_data(symbol=symbol, timeframe=timeframe, count=count)


@router.get("/regime/{symbol}")
async def get_quant_regime(
    symbol: str,
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
    count: int = Query(default=300, ge=60, le=2000),
) -> dict[str, Any]:
    return _require_qr(services).classify_market_regime(symbol=symbol, timeframe=timeframe, count=count)


@router.post("/meta-label/evaluate")
async def evaluate_meta_label(
    services: ServicesDep,
    symbol: str = Query(default="EURUSD"),
    timeframe: str = Query(default="M15"),
    strategy_id: str = Query(default="TF_01"),
) -> dict[str, Any]:
    return _require_qr(services).evaluate_meta_label_and_calibration(
        symbol=symbol, timeframe=timeframe, strategy_id=strategy_id
    )


@router.post("/ablation")
async def run_ablation(
    services: ServicesDep,
    symbol: str = Query(default="EURUSD"),
    timeframe: str = Query(default="M15"),
) -> dict[str, Any]:
    return _require_qr(services).run_ablation_study(symbol=symbol, timeframe=timeframe)


@router.get("/libraries")
async def get_quant_libraries(services: ServicesDep) -> dict[str, Any]:
    return _require_qr(services).get_library_manifest()


@router.get("/indicator-parity/{symbol}")
async def get_indicator_parity(
    symbol: str,
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
    count: int = Query(default=300, ge=60, le=2000),
) -> dict[str, Any]:
    return _require_qr(services).run_indicator_parity(symbol=symbol, timeframe=timeframe, count=count)


@router.get("/quantstats")
async def get_quantstats_report(
    services: ServicesDep,
    account_mode: str = Query(default="MT5_DEMO"),
) -> dict[str, Any]:
    return _require_qr(services).run_quantstats_analytics(account_mode=account_mode)


@router.post("/vectorbt-research")
async def run_vectorbt_research_endpoint(
    services: ServicesDep,
    symbol: str = Query(default="EURUSD"),
    timeframe: str = Query(default="M15"),
) -> dict[str, Any]:
    return _require_qr(services).run_vectorbt_research(symbol=symbol, timeframe=timeframe)


@router.post("/discovery")
async def run_discovery_matrix(
    services: ServicesDep,
    count: int = Query(default=600, ge=200, le=2000),
) -> dict[str, Any]:
    return _require_qr(services).run_strategy_discovery_matrix(count=count)


@router.get("/tf01-audit/{symbol}")
async def get_tf01_loss_audit(
    symbol: str,
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
) -> dict[str, Any]:
    return _require_qr(services).audit_tf01_loss_causes(symbol=symbol, timeframe=timeframe)


@router.get("/exit-research/{symbol}")
async def get_exit_research(
    symbol: str,
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
    strategy_id: str = Query(default="TF_01"),
) -> dict[str, Any]:
    return _require_qr(services).run_exit_policy_research(
        symbol=symbol, timeframe=timeframe, strategy_id=strategy_id
    )

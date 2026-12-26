"""Phase 57 — Read-Only Market Microstructure API Routes."""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.core.phase57_microstructure_engine import (
    PROVIDER_CAPABILITIES,
    SAFETY_LOCK,
    WAIT_REASONS,
    MarketMicrostructureIntelligenceEngine,
    check_personal_capital_liquidity,
    evaluate_32_acceptance_gates,
)

router = APIRouter(prefix="/microstructure", tags=["microstructure"])

_ENGINE = MarketMicrostructureIntelligenceEngine()


@router.get("/status")
def get_microstructure_status() -> dict:
    return {
        **_ENGINE.health_status(),
        "provider_capabilities_count": len(PROVIDER_CAPABILITIES),
        "wait_reasons": list(WAIT_REASONS),
    }


@router.get("/providers")
def get_provider_capabilities() -> dict:
    return {"providers": PROVIDER_CAPABILITIES, "safety_lock": SAFETY_LOCK}


@router.get("/capital-check")
def get_capital_liquidity_check(
    capital_usdt: float = Query(100.0, gt=0),
    price: float = Query(90_000.0, gt=0),
    stop_distance_pct: float = Query(0.02, gt=0, lt=0.5),
    risk_pct: float = Query(0.01, gt=0, le=0.05),
) -> dict:
    return check_personal_capital_liquidity(
        capital_usdt=capital_usdt,
        price=price,
        stop_distance_pct=stop_distance_pct,
        risk_pct=risk_pct,
    )


@router.get("/blockers")
def get_microstructure_blockers() -> dict:
    return evaluate_32_acceptance_gates(
        {
            "G01_dependency_integration": True,
            "G02_provider_capability_verification": True,
            "G03_market_data_integrity": True,
            "G05_orderbook_synchronization": True,
            "G06_trade_flow_integrity": True,
            "G07_liquidity_intelligence": True,
            "G08_derivatives_data_integrity": True,
            "G09_cross_exchange_normalization": True,
            "G10_feature_causality": True,
            "G14_entry_feasibility": True,
            "G15_execution_cost_integrity": True,
            "G16_personal_capital_feasibility": True,
            "G17_probability_calibration": False,
            "G18_positive_net_expectancy": False,
            "G19_profit_factor_qualification": False,
            "G21_cost_robustness": False,
            "G26_prospective_validation": False,
            "G29_m18_risk_firewall": True,
            "G30_security": True,
            "G31_independent_review": False,
            "G32_manual_signal_certification": False,
        }
    )

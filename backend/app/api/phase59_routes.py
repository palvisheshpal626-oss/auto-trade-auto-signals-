"""Phase 59 — Read-Only Multi-Agent, Model Router, Strategy Arena & Consensus APIs."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.phase59_multi_agent import (
    AGENT_REGISTRY,
    SAFETY_LOCK,
    MultiAgentTradingOrchestrator,
    evaluate_39_gates,
)

router = APIRouter(tags=["phase59-multi-agent"])
_ORCH = MultiAgentTradingOrchestrator()


@router.get("/agents/status")
def get_agents_status() -> dict:
    return _ORCH.status()


@router.get("/agents/registry")
def get_agents_registry() -> dict:
    return {"total": len(AGENT_REGISTRY), "agents": AGENT_REGISTRY}


@router.get("/model-router/status")
def get_model_router_status() -> dict:
    return {"status": "IMPLEMENTED_WITH_FALLBACK_GUARD", "fallback_policy": "MODEL_UNAVAILABLE_WAIT", "safety_lock": SAFETY_LOCK}


@router.get("/strategy-arena/status")
def get_strategy_arena_status() -> dict:
    return {"champion_status": "NO_VALIDATED_CHAMPION", "auto_promotion_applied": False, "safety_lock": SAFETY_LOCK}


@router.get("/consensus/status")
def get_consensus_status() -> dict:
    return evaluate_39_gates(
        {
            "G01_dependency_recovery": True,
            "G02_repository_integration": True,
            "G03_agent_registry_integrity": True,
            "G04_agent_execution_integrity": True,
            "G05_shared_evidence_integrity": True,
            "G06_market_data_integrity": True,
            "G07_agent_orchestration": True,
            "G08_failure_isolation": True,
            "G09_agent_independence": True,
            "G10_agent_performance_tracking": True,
            "G12_structured_debate": True,
            "G13_adversarial_review": True,
            "G14_dynamic_model_routing": True,
            "G16_strategy_competition": True,
            "G17_champion_governance": True,
            "G21_economic_consensus": True,
            "G22_probability_calibration": False,
            "G23_positive_net_expectancy": False,
            "G24_profit_factor_qualification": False,
            "G26_cost_robustness": False,
            "G31_m18_risk_firewall": True,
            "G34_prospective_validation": False,
            "G37_security": True,
            "G38_independent_review": False,
            "G39_manual_signal_certification": False,
        }
    )

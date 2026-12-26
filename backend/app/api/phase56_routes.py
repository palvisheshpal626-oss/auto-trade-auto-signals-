"""Phase 56 — Read-Only Autonomous Research Lab API Routes (Section 80)."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.phase56_research_lab import (
    RESEARCH_AGENTS,
    SAFETY_LOCK,
    AutonomousQuantResearchController,
    evaluate_32_lab_gates,
)

router = APIRouter(prefix="/research-lab", tags=["research-lab"])

_CONTROLLER = AutonomousQuantResearchController()


@router.get("/status")
def get_research_lab_status() -> dict:
    return {
        "controller_state": _CONTROLLER.state,
        "checkpoint_id": _CONTROLLER.checkpoint_id,
        "agents_count": len(RESEARCH_AGENTS),
        "safety_lock": SAFETY_LOCK,
        "champion_status": "NO_APPROVED_CHAMPION",
        "economic_edge_status": "NO_VALIDATED_ECONOMIC_EDGE",
        "manual_status": "MANUAL_SIGNAL_NOT_READY",
    }


@router.get("/agents")
def get_research_agents() -> dict:
    return {"total": len(RESEARCH_AGENTS), "agents": list(RESEARCH_AGENTS)}


@router.get("/blockers")
def get_research_lab_blockers() -> dict:
    return evaluate_32_lab_gates(
        {
            "G01_dependency_recovery": True,
            "G02_functional_repository_integration": True,
            "G03_research_controller_reliability": True,
            "G04_research_agent_functionality": True,
            "G05_dataset_integrity": True,
            "G06_feature_causality": True,
            "G07_factor_discovery_integrity": True,
            "G08_strategy_generation_integrity": True,
            "G09_evolution_integrity": True,
            "G10_model_training_integrity": True,
            "G11_ensemble_integrity": True,
            "G12_calibration_integrity": False,
            "G13_experiment_reproducibility": True,
            "G14_protected_evaluation_integrity": True,
            "G15_independent_backtesting": True,
            "G16_multiple_testing_control": False,
            "G17_positive_net_expectancy": False,
            "G18_profit_factor_qualification": False,
            "G19_drawdown_qualification": True,
            "G20_cost_robustness": False,
            "G21_monte_carlo_robustness": True,
            "G22_capital_feasibility": True,
            "G23_manual_execution_feasibility": True,
            "G24_portfolio_risk_qualification": True,
            "G25_prospective_validation": False,
            "G26_independent_evidence_sufficiency": False,
            "G27_learning_integrity": True,
            "G28_m18_risk_firewall": True,
            "G29_operational_reliability": True,
            "G30_research_security": True,
            "G31_independent_review": False,
            "G32_manual_signal_certification": False,
        }
    )

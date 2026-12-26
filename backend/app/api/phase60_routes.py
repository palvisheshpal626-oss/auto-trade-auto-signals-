"""Phase 60 — Read-Only Final Acceptance API Routes."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.phase60_final_acceptance import (
    DEFAULT_BLOCKERS,
    SAFETY_LOCK,
    evaluate_46_final_gates,
)

router = APIRouter(prefix="/final-acceptance", tags=["phase60-final-acceptance"])

_GATES: dict[str, str] = {
    "G01_phase_prerequisite_integrity": "PASS",
    "G02_dependency_recovery": "PASS",
    "G03_repository_integration": "PASS",
    "G04_market_data_integrity": "PASS",
    "G05_instrument_specification_integrity": "PASS",
    "G06_scanner_coverage": "PASS",
    "G07_feature_causality": "PASS",
    "G08_strategy_implementation": "PASS",
    "G09_model_implementation": "PASS",
    "G10_regime_compatibility": "PASS",
    "G11_microstructure_integrity": "PASS",
    "G12_agent_execution": "PASS",
    "G13_agent_evidence_independence": "PASS",
    "G14_model_routing_validation": "PASS",
    "G15_economic_consensus": "PASS",
    "G16_meta_labeling_validation": "PENDING",
    "G17_probability_calibration": "FAIL",
    "G18_positive_net_expectancy": "FAIL",
    "G19_economic_win_rate_evidence": "FAIL",
    "G20_profit_factor_qualification": "FAIL",
    "G21_drawdown_qualification": "PASS",
    "G22_cost_robustness": "FAIL",
    "G23_parameter_stability": "FAIL",
    "G24_independent_backtesting": "PASS",
    "G25_statistical_validity": "FAIL",
    "G26_independent_event_adequacy": "PENDING",
    "G27_prospective_validation": "PENDING",
    "G28_entry_feasibility": "PASS",
    "G29_stop_loss_validity": "PASS",
    "G30_take_profit_validity": "PASS",
    "G31_minimum_net_reward_risk": "PASS",
    "G32_manual_execution_feasibility": "PASS",
    "G33_personal_capital_feasibility": "PASS",
    "G34_position_sizing_integrity": "PASS",
    "G35_portfolio_risk": "PASS",
    "G36_m18_risk_firewall": "PASS",
    "G37_signal_freshness": "PASS",
    "G38_certificate_revocation": "PASS",
    "G39_learning_integrity": "PASS",
    "G40_protected_dataset_integrity": "PASS",
    "G41_system_reliability": "PASS",
    "G42_security": "PASS",
    "G43_independent_review": "PENDING",
    "G44_legal_and_venue_eligibility": "PENDING",
    "G45_operator_acceptance": "PENDING",
    "G46_final_manual_signal_certification": "FAIL",
}


@router.get("/status")
def get_final_acceptance_status() -> dict:
    return {**evaluate_46_final_gates(_GATES), "safety_lock": SAFETY_LOCK}


@router.get("/gates")
def get_final_acceptance_gates() -> dict:
    return {"total": len(_GATES), "gates": _GATES}


@router.get("/blockers")
def get_final_acceptance_blockers() -> dict:
    return {"total": len(DEFAULT_BLOCKERS), "blockers": list(DEFAULT_BLOCKERS)}

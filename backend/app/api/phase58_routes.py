"""Phase 58 — Read-Only Predictive Regime, Volatility & Adaptive Strategy API Routes."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.phase58_predictive_regime import (
    SAFETY_LOCK,
    WAIT_REASONS,
    PredictiveMarketRegimeEngine,
    evaluate_37_gates,
)

router = APIRouter(tags=["phase58-predictive-regime"])
_ENGINE = PredictiveMarketRegimeEngine()


@router.get("/regime/status")
def get_regime_status() -> dict:
    return {**_ENGINE.health_status(), "wait_reasons": list(WAIT_REASONS)}


@router.get("/regime/current")
def get_regime_current() -> dict:
    return {
        "observed_regime": "UNCERTAIN_DIRECTION",
        "volatility_regime": "NORMAL_VOLATILITY",
        "liquidity_regime": "LIQUIDITY_UNCERTAIN",
        "forecast_is_observed": False,
        "safety_lock": SAFETY_LOCK,
    }


@router.get("/volatility/forecast")
def get_volatility_forecast() -> dict:
    return {
        "models_available": ["PERSISTENCE", "EWMA_94", "PARKINSON", "GARCH_1_1", "LGBM_QUANTILE"],
        "status": "RESEARCH_ONLY_SEE_PHASE_58_REPORT",
        "safety_lock": SAFETY_LOCK,
    }


@router.get("/adaptive-strategies/blockers")
def get_adaptive_strategies_blockers() -> dict:
    return evaluate_37_gates(
        {
            "G01_dependency_recovery": True,
            "G02_repository_integration": True,
            "G03_market_data_integrity": True,
            "G04_feature_causality": True,
            "G05_current_regime_detection": True,
            "G06_regime_transition_forecasting": True,
            "G09_volatility_forecasting": True,
            "G10_volatility_interval_coverage": True,
            "G11_liquidity_stress_prediction": False,
            "G15_model_training_integrity": True,
            "G22_probability_calibration": False,
            "G23_positive_net_expectancy": False,
            "G24_profit_factor_qualification": False,
            "G26_cost_robustness": False,
            "G29_statistical_validation": False,
            "G31_prospective_validation": False,
            "G34_m18_risk_firewall": True,
            "G35_security": True,
            "G36_independent_review": False,
            "G37_manual_signal_certification": False,
        }
    )

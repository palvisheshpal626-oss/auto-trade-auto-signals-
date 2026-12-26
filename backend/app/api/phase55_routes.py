"""Phase 55 — Read-Only Simulation & Dependency Registry API Routes (Section 94)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from fastapi import APIRouter, Query

from app.core.phase55_live_simulation import (
    SAFETY_LOCK,
    evaluate_35_acceptance_gates,
    simulate_capital_survival_mc,
)

router = APIRouter(tags=["phase55-simulation-dependencies"])

_DOCS_DIR = Path(__file__).resolve().parents[3] / "docs"
_DEFAULT_ACCOUNTS = [25.0, 50.0, 100.0, 250.0, 500.0, 1000.0, 5000.0, 10000.0]


def _load_registry() -> dict:
    fp = _DOCS_DIR / "PHASE_55_MASTER_DEPENDENCY_REGISTRY.json"
    if not fp.exists():
        return {"total_unique_dependencies": 0, "unclassified_dependencies": 0, "counts_by_status": {}, "entries": []}
    return json.loads(fp.read_text(encoding="utf-8"))


@router.get("/simulation/status")
def get_simulation_status() -> dict:
    return {
        "mode": "LIVE_MARKET_SHADOW",
        "safety_lock": SAFETY_LOCK,
        "accounts_configured": len(_DEFAULT_ACCOUNTS),
        "acceptance_status": "MANUAL_SIGNAL_NOT_READY",
        "champion_status": "NO_APPROVED_CHAMPION",
    }


@router.get("/simulation/accounts")
def get_simulation_accounts() -> dict:
    return {
        "mode": "LIVE_VIRTUAL_EXECUTION",
        "isolated_from_broker": True,
        "accounts": [{"capital_usdt": cap, "risk_pct": 0.50, "broker_pnl_delta": 0.0} for cap in _DEFAULT_ACCOUNTS],
    }


@router.get("/simulation/monte-carlo")
def get_simulation_monte_carlo(
    capital_usdt: float = Query(100.0, gt=0),
    risk_pct: float = Query(0.50, gt=0, le=2.0),
    n_sims: int = Query(1000, ge=100, le=10000),
) -> dict:
    sample_r = np.array([1.2, -1.0, -0.8, 0.5, -1.0, 1.5, -1.0, -0.5, 0.9, -1.0], dtype=float)
    res = simulate_capital_survival_mc(capital_usdt, sample_r, risk_pct=risk_pct, n_sims=n_sims, seed=42)
    return {**res, "series_note": "BOUNDED_API_DEMO_SERIES_SEE_PHASE_55_REPORT_FOR_P43_LEDGER"}


@router.get("/simulation/acceptance")
def get_simulation_acceptance() -> dict:
    return evaluate_35_acceptance_gates(
        {
            "G01_dependency_integrity": True,
            "G02_production_env_integrity": True,
            "G03_market_data_integrity": True,
            "G04_market_data_freshness": True,
            "G05_scanner_coverage": True,
            "G06_causal_feature_integrity": True,
            "G07_strategy_validation": False,
            "G08_model_validation": False,
            "G09_probability_calibration": False,
            "G10_positive_expectancy": False,
            "G11_profit_factor": False,
            "G12_drawdown": True,
            "G13_cost_robustness": False,
            "G14_prospective_evidence": False,
            "G15_independent_event_sufficiency": False,
            "G29_m18_risk_firewall": True,
            "G31_signal_certification_integrity": True,
            "G32_independent_review": False,
            "G33_operator_acceptance": False,
            "G34_regulatory_review_india": False,
            "G35_final_manual_acceptance": False,
        }
    )


@router.get("/dependencies/status")
def get_dependencies_status() -> dict:
    reg = _load_registry()
    return {
        "python_version": reg.get("python_version"),
        "total_unique_dependencies": reg.get("total_unique_dependencies", 0),
        "unclassified_dependencies": reg.get("unclassified_dependencies", 0),
        "counts_by_status": reg.get("counts_by_status", {}),
    }


@router.get("/dependencies/registry")
def get_dependencies_registry(status: str | None = Query(None)) -> dict:
    reg = _load_registry()
    entries = reg.get("entries", [])
    if status:
        entries = [e for e in entries if e.get("status") == status]
    return {"total": len(entries), "entries": entries}

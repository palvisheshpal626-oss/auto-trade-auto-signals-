"""Master Repair Regression Tests: Hunter Model-Version Guard & M02 Coverage Funnel."""

from __future__ import annotations

from app.opportunities.hunter import OpportunityHunterConfig, evaluate_80pct_gate
from app.scanner.models import ScannerOverview
from datetime import UTC, datetime


def test_hunter_blocks_modelless_high_probability() -> None:
    """Uncalibrated/model-less 1.0 probability MUST NOT pass or count as CALIBRATED."""
    cfg = OpportunityHunterConfig(hunter_enabled=True, min_calibrated_win_probability=0.80)
    cand = {
        "symbol": "EURCHF",
        "direction": "BUY",
        "selected_strategy": "RV_01",
        "signal_freshness_sec": 1.0,
        "quant_intelligence": {
            "calibration_status": "CALIBRATED",
            "calibrated_probability": 1.0,
            "raw_probability": 0.65,
            "model_version": None,  # Missing model version!
            "expected_net_value_r": 0.25,
            "regime_compatible": True,
            "data_valid": True,
            "training_audit": {"labeled_examples": 60},
        },
    }
    res = evaluate_80pct_gate(cand, cfg)
    assert res.passed is False
    assert res.decision == "ABSTAIN"
    assert res.calibrated_probability is None
    assert res.calibration_status == "UNCALIBRATED"


def test_scanner_overview_exposes_coverage_funnel() -> None:
    ov = ScannerOverview(
        total_discovered=13133,
        total_scanned=350,
        tradable_count=350,
        timestamp_utc=datetime.now(UTC),
        coverage_funnel={
            "discovered": 13133,
            "tradable": 350,
            "session_eligible": 0,
            "data_eligible": 0,
            "scanned_batch": 350,
            "analyzed": 0,
        },
    )
    assert ov.coverage_funnel["discovered"] == 13133
    assert ov.coverage_funnel["analyzed"] == 0

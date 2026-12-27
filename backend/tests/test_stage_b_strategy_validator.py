"""Regression tests for Stage B 8-strategy purged OOS validation artifact."""
from __future__ import annotations

import json
from pathlib import Path

ARTIFACT = (
    Path(__file__).resolve().parents[1]
    / "app"
    / "crypto_futures"
    / "artifacts"
    / "stage_b_8strat_oos_validation_v1.json"
)


def test_oos_artifact_exists_and_prevents_unvalidated_promotion():
    assert ARTIFACT.exists(), "Run stage_b_strategy_validator to generate OOS evidence"
    data = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert data["artifact_version"] == "stage-b-8strat-oos-v1.0.0"
    assert len(data["sha256"]) == 64
    assert len(data["strategies"]) == 8
    # Verify strict gate invariant: every strategy marked passes_oos_gate=True must truly satisfy criteria
    for name, res in data["strategies"].items():
        o1 = res["oos_1x_20bps"]
        o2 = res["oos_2x_40bps"]
        expected_pass = (
            o1["n_trades"] >= 100
            and o1["profit_factor"] >= 1.50
            and o1["net_expectancy_bps"] > 0.0
            and o2["profit_factor"] >= 1.10
        )
        assert res["passes_oos_gate"] is expected_pass, f"Gate mismatch for {name}"

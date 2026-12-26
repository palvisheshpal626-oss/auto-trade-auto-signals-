"""Phase 56: Autonomous Quant Research Lab & Strategy Evolution tests."""

from __future__ import annotations

from pathlib import Path

from app.core.phase56_research_lab import (
    RESEARCH_AGENTS,
    SAFETY_LOCK,
    AutonomousQuantResearchController,
    StrategyGenome,
    calc_binary_expectancy_r,
    check_economic_qualification,
    check_independent_event_count,
    evaluate_32_lab_gates,
    format_moti_phase56_summary,
    mutate_genome_bounded,
    validate_symbolic_expression,
)


def test_phase56_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section87_fixtures_a_b_c_e_f_g_l() -> None:
    # Fixture A: 0.60 * 1.8 - 0.40 * 1.0 = +0.68R
    assert calc_binary_expectancy_r(0.60, 1.8, 1.0) == 0.68

    # Fixture B: 0.70 * 0.3 - 0.30 * 1.0 = -0.09R (high WR still negative EV)
    assert calc_binary_expectancy_r(0.70, 0.3, 1.0) == -0.09

    # Fixture C: future indexing / eval / exec rejected
    assert validate_symbolic_expression("close.shift(-1) / close - 1")["valid"] is False
    assert validate_symbolic_expression("eval('1+1')")["valid"] is False
    assert validate_symbolic_expression("(close - sma(close, 24)) / std(close, 24)")["valid"] is True

    # Fixture E: correlated duplicate signals count as 1 independent event
    assert check_independent_event_count(["evt-btc-1", "evt-btc-1"]) == 1

    # Fixture F: genome increasing mandatory max risk is rejected
    bad_genome = StrategyGenome(
        strategy_id="g-bad",
        parent_strategy_ids=[],
        generation=0,
        direction="LONG",
        instrument_group="TIER1_CRYPTO",
        regime_conditions=["TREND_UP"],
        feature_conditions=["ret_24 > 0"],
        entry_policy="MARKET",
        stop_policy="ATR_2X",
        target_policy="R_2X",
        holding_policy="24H",
        max_risk_pct=2.50,
    )
    assert bad_genome.validate()["valid"] is False

    # Fixture G: positive gross, negative net -> rejected
    assert check_economic_qualification(gross_return_bps=12.0, net_return_bps=-4.0)["qualified"] is False

    # Fixture L: failed mandatory gates -> NO_APPROVED_CHAMPION, WAIT
    ev = evaluate_32_lab_gates({"G01_dependency_recovery": True, "G17_positive_net_expectancy": False})
    assert ev["champion_status"] == "NO_APPROVED_CHAMPION"
    assert ev["economic_edge_status"] == "NO_VALIDATED_ECONOMIC_EDGE"
    assert ev["manual_status"] == "MANUAL_SIGNAL_NOT_READY"
    assert ev["final_signal"] == "WAIT"
    assert ev["real_execution_authorized"] is False


def test_controller_lifecycle_and_bounded_evolution() -> None:
    ctrl = AutonomousQuantResearchController()
    assert ctrl.start("w1")["ok"] is True
    assert ctrl.start("w1")["ok"] is False  # duplicate worker prevented
    assert ctrl.pause()["state"] == "PAUSED"
    assert ctrl.resume()["state"] == "RUNNING"
    assert ctrl.checkpoint("ckpt-56")["checkpoint_id"] == "ckpt-56"
    assert ctrl.stop()["state"] == "STOPPED"
    assert ctrl.recover()["state"] == "RUNNING"

    parent = StrategyGenome(
        strategy_id="g-0",
        parent_strategy_ids=[],
        generation=0,
        direction="LONG",
        instrument_group="TIER1_CRYPTO",
        regime_conditions=["MEAN_REV"],
        feature_conditions=["zscore_24 < -1.0"],
        entry_policy="CLOSE",
        stop_policy="ATR_2X",
        target_policy="R_2X",
        holding_policy="24H",
        max_risk_pct=1.0,
    )
    child = mutate_genome_bounded(parent, child_id="g-1", new_holding_policy="48H")
    assert child.generation == 1
    assert child.parent_strategy_ids == ["g-0"]
    assert child.validate()["valid"] is True
    assert len(RESEARCH_AGENTS) == 25

    msg = format_moti_phase56_summary({"factors_evaluated": 10, "genomes_evaluated": 24, "generations": 4, "models_trained": 4})
    assert msg.startswith("Hi Vishesh!")
    assert "live trading remains disabled" in msg.lower()


def test_phase56_artifacts_exist() -> None:
    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    artifacts = list(docs_dir.glob("PHASE_56_*"))
    assert len(artifacts) == 57, f"Expected 57 Phase 56 artifacts, found {len(artifacts)}"
    for fp in artifacts:
        assert fp.stat().st_size > 80, f"Artifact too small: {fp.name}"

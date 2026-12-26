"""Phase 59: Multi-Agent Intelligence, Strategy Arena & Consensus tests."""

from __future__ import annotations

from pathlib import Path

from app.core.phase59_multi_agent import (
    AGENT_REGISTRY,
    SAFETY_LOCK,
    MultiAgentTradingOrchestrator,
    count_independent_evidence_groups,
    count_independent_market_events,
    deny_credential_access,
    detect_same_horizon_conflict,
    evaluate_39_gates,
    evaluate_expectancy_r,
    format_moti_phase59_summary,
    process_learning_event_once,
    resolve_consensus,
    route_model_with_fallback,
    select_champion_from_arena,
    validate_dag_acyclic,
    validate_prospective_timing,
)


def test_phase59_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section132_fixtures_a_to_o() -> None:
    # Fixture A: 8 LONG vs 2 SHORT, M18 rejects -> WAIT
    assert resolve_consensus(long_votes=8, short_votes=2, m18_approved=False, calibrated_probability=0.7)["decision"] == "WAIT"

    # Fixture B: 10 correlated technical agents = 1 evidence group
    assert count_independent_evidence_groups(["RSI_FAMILY"] * 10) == 1

    # Fixture C: 90% agreement, no calibrated prob -> null & WAIT
    c = resolve_consensus(long_votes=9, short_votes=1, m18_approved=True, calibrated_probability=None)
    assert c["calibrated_probability"] is None and c["decision"] == "WAIT"

    # Fixture D: 80% * 0.20 - 20% * 1.00 = -0.04R -> rejected
    d = evaluate_expectancy_r(0.80, 0.20, 1.00)
    assert d["expected_return_r"] == -0.04 and d["economically_qualified"] is False

    # Fixture E: 60% * 1.80 - 40% * 1.00 = +0.68R -> positive EV alone != certified
    e = evaluate_expectancy_r(0.60, 1.80, 1.00)
    assert e["expected_return_r"] == 0.68 and e["certified"] is False

    # Fixture F: different horizons != automatic contradiction
    assert detect_same_horizon_conflict("LONG", "15m", "SHORT", "24h")["conflict"] is False
    assert detect_same_horizon_conflict("LONG", "24h", "SHORT", "24h")["conflict"] is True

    # Fixture G: all fail cost stress -> NO_VALIDATED_CHAMPION
    assert select_champion_from_arena([{"strategy_id": "s1", "passed_cost_stress": False, "positive_net_ev": True}])["champion_status"] == "NO_VALIDATED_CHAMPION"

    # Fixture H: required order-book agent unavailable -> WAIT
    assert resolve_consensus(long_votes=5, short_votes=0, m18_approved=True, calibrated_probability=0.6, required_agents_available=False)["decision"] == "WAIT"

    # Fixture I: no validated fallback -> MODEL_UNAVAILABLE, WAIT
    i = route_model_with_fallback(False, False)
    assert i["decision"] == "WAIT" and i["reason"] == "MODEL_UNAVAILABLE"

    # Fixture K: 100 overlapping signals from 1 event = 1 independent event
    assert count_independent_market_events(["btc-evt-1"] * 100) == 1

    # Fixture L: 100 USDT permitted risk 0.50 < min qty risk 1.20 -> WAIT
    assert resolve_consensus(long_votes=5, short_votes=0, m18_approved=True, calibrated_probability=0.65, permitted_risk_usdt=0.50, min_qty_risk_usdt=1.20)["decision"] == "WAIT"

    # Fixture M: prediction after outcome -> rejected
    assert validate_prospective_timing(200.0, 100.0)["accepted"] is False
    assert validate_prospective_timing(50.0, 100.0)["accepted"] is True

    # Fixture N: learning event replayed -> processed once
    seen: set[str] = set()
    assert process_learning_event_once("evt-1", seen)["processed"] is True
    assert process_learning_event_once("evt-1", seen)["processed"] is False

    # Fixture O: credential access denied & incident recorded
    o = deny_credential_access("A40", "broker_api_key_secret")
    assert o["allowed"] is False and o["incident_recorded"] is True


def test_registry_dag_gates_and_moti() -> None:
    assert len(AGENT_REGISTRY) == 76
    assert validate_dag_acyclic({"data": ["tech"], "tech": ["consensus"], "consensus": []}) is True
    assert validate_dag_acyclic({"a": ["b"], "b": ["a"]}) is False
    assert MultiAgentTradingOrchestrator().status()["agents_registered"] == 76

    g = evaluate_39_gates({"G01_dependency_recovery": True, "G23_positive_net_expectancy": False})
    assert g["champion_status"] == "NO_VALIDATED_CHAMPION"
    assert g["manual_status"] == "MANUAL_SIGNAL_NOT_READY"
    assert g["final_signal"] == "WAIT"
    assert g["real_execution_authorized"] is False

    msg = format_moti_phase59_summary({"agents_registered": 76, "ablation_count": 5})
    assert msg.startswith("Hi Vishesh!")
    assert "live trading remains disabled" in msg.lower()


def test_phase59_artifacts_exist() -> None:
    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    artifacts = list(docs_dir.glob("PHASE_59_*"))
    assert len(artifacts) == 61, f"Expected 61 Phase 59 artifacts, found {len(artifacts)}"
    for fp in artifacts:
        assert fp.stat().st_size > 80, f"Artifact too small: {fp.name}"

"""Phase 60: Final Acceptance, Economic Edge & Personal Capital Readiness tests."""

from __future__ import annotations

from pathlib import Path

from app.core.phase60_final_acceptance import (
    DEFAULT_BLOCKERS,
    SAFETY_LOCK,
    check_net_rr_fixture_c,
    check_signal_certification,
    count_independent_events,
    eval_binary_trade_cohort,
    evaluate_46_final_gates,
    format_moti_phase60_summary,
    process_learning_once,
    reserve_portfolio_risk_atomic,
)


def test_phase60_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section108_fixtures_a_to_k() -> None:
    # Fixture A: 60 wins @ 1.80R, 40 losses @ -1.00R -> WR 60%, +68R, EV +0.68R, PF 2.70
    a = eval_binary_trade_cohort(60, 40, 1.80, 1.00)
    assert a["win_rate"] == 0.60
    assert a["total_net_r"] == 68.0
    assert a["net_expectancy_r"] == 0.68
    assert a["profit_factor"] == 2.70
    assert a["economically_qualified"] is True

    # Fixture B: 80 wins @ 0.20R, 20 losses @ -1.00R -> WR 80%, -4R, EV -0.04R, PF 0.80 -> rejected
    b = eval_binary_trade_cohort(80, 20, 0.20, 1.00)
    assert b["win_rate"] == 0.80
    assert b["total_net_r"] == -4.0
    assert b["net_expectancy_r"] == -0.04
    assert b["profit_factor"] == 0.80
    assert b["economically_qualified"] is False

    # Fixture C: 1.90 / 1.10 = 1.72727 < 1.80 -> rejected
    c = check_net_rr_fixture_c(2.00, 1.00, 0.10, min_rr=1.80)
    assert abs(c["net_reward_risk"] - 1.72727) < 1e-4
    assert c["qualified"] is False

    # Fixture D: 100 USDT permitted 0.50 < min qty 1.20 -> WAIT
    assert check_signal_certification(calibrated_probability=0.70, cost_stress_passed=True, permitted_risk_usdt=0.50, required_risk_usdt=1.20)["decision"] == "WAIT"

    # Fixture E: calibrated_probability=None -> no certified signal
    e = check_signal_certification(calibrated_probability=None, cost_stress_passed=True)
    assert e["certified"] is False and e["calibrated_probability"] is None

    # Fixture F: cost stress failed -> no certification
    assert check_signal_certification(calibrated_probability=0.85, cost_stress_passed=False)["certified"] is False

    # Fixture G: 100 overlapping signals -> 1 independent event
    assert count_independent_events(["btc-evt-1"] * 100) == 1

    # Fixture H: expired signal -> revoked
    assert check_signal_certification(calibrated_probability=0.70, cost_stress_passed=True, signal_expired=True)["status"] == "CERTIFICATION_REVOKED_EXPIRED"

    # Fixture I: atomic portfolio reservation prevents double allocation
    r1 = reserve_portfolio_risk_atomic(1.0, 1.0)
    r2 = reserve_portfolio_risk_atomic(r1["remaining_usdt"], 1.0)
    assert r1["reserved"] is True and r2["reserved"] is False

    # Fixture J: duplicate learning replay processed once
    seen: set[str] = set()
    assert process_learning_once("ev-1", seen)["processed"] is True
    assert process_learning_once("ev-1", seen)["processed"] is False

    # Fixture K: all strategies fail -> NO_VALIDATED_CHAMPION, WAIT
    k = check_signal_certification(calibrated_probability=0.70, cost_stress_passed=True, all_strategies_failed=True)
    assert k["champion_status"] == "NO_VALIDATED_CHAMPION" and k["decision"] == "WAIT"


def test_46_gates_blockers_and_moti() -> None:
    res = evaluate_46_final_gates({"G01": "PASS", "G18": "FAIL", "G27": "PENDING"})
    assert res["readiness_level"] == "LEVEL 2: SHADOW_RESEARCH_SIGNALS"
    assert res["champion_status"] == "NO_VALIDATED_CHAMPION"
    assert res["economic_edge_status"] == "NO_VALIDATED_ECONOMIC_EDGE"
    assert res["manual_signal_status"] == "MANUAL_SIGNAL_NOT_READY"
    assert res["final_signal"] == "WAIT"
    assert res["real_execution_authorized"] is False
    assert len(DEFAULT_BLOCKERS) >= 8

    msg = format_moti_phase60_summary({"total_gates": 46, "pass_count": 32, "fail_count": 8, "pending_count": 6, "blocked_count": 0})
    assert msg.startswith("Hi Vishesh!")
    assert "live trading remains disabled" in msg.lower()


def test_phase60_artifacts_exist() -> None:
    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    artifacts = list(docs_dir.glob("PHASE_60_*"))
    assert len(artifacts) == 57, f"Expected 57 Phase 60 artifacts, found {len(artifacts)}"
    for fp in artifacts:
        assert fp.stat().st_size > 80, f"Artifact too small: {fp.name}"

"""Phase 55: Dependency Recovery, Live Simulation & 35-Gate Acceptance tests."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from app.core.phase43_learning_repair import classify_forensic_record
from app.core.phase52_validation_mc import certify_strategy_gate
from app.core.phase54_personal_certification import (
    calc_effective_risk_budget,
    handle_moti_personal_request,
    reserve_risk_budget,
    size_personal_position,
)
from app.core.phase55_live_simulation import (
    SAFETY_LOCK,
    evaluate_35_acceptance_gates,
    format_moti_phase55_summary,
    simulate_capital_survival_mc,
    simulate_limit_fill_conservative,
    simulate_stop_fill,
)


def test_phase55_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section98_fixtures_a_b_e_l_sizing_and_locks() -> None:
    a = calc_effective_risk_budget(100.0, 1.0, 2.0, 3.0, 6.0, 5.0)
    assert a["preliminary_risk_usdt"] == 1.0

    b = size_personal_position(100, 98, "1.00", qty_step="0.05", min_notional_usdt="5.0", adverse_cost_usdt="0.10")
    assert b["feasible"] is True and float(b["total_risk_usdt"]) <= 1.0

    e1 = reserve_risk_budget(1.0, 1.0)
    e2 = reserve_risk_budget(e1["remaining_after"], 1.0)
    assert e1["reserved"] is True and e2["reserved"] is False

    lk = calc_effective_risk_budget(100.0, 1.0, 2.0, 3.0, 6.0, 5.0, daily_loss_lock_active=True)
    assert lk["new_certified_entries_allowed"] is False


def test_section98_fixtures_c_d_k_m_n_o_simulation() -> None:
    c = simulate_limit_fill_conservative(price_touched=True, sufficient_fill_evidence=False)
    assert c["filled"] is False and c["status"] == "WAITING_FOR_FILL"

    d_out, d_elig, _, _, _ = classify_forensic_record("UNKNOWN_INTRABAR", None, None, None)
    assert d_out == "AMBIGUOUS" and d_elig == "AMBIGUOUS_PRICE_PATH"

    k = simulate_stop_fill("LONG", entry_price=100.0, planned_stop=98.0, actual_exec_price=97.0, quantity=2.0, fees_usdt=0.2)
    assert k["actual_net_pnl"] == -6.2
    assert k["adverse_stop_slippage_usdt"] == 2.0
    assert k["broker_real_pnl_delta"] == 0.0  # Fixture N: virtual trade never alters broker P&L

    m_out, _, _, _, _ = classify_forensic_record("MISSED_TP2_WIN", 2.0, 0.2, 2.1)
    assert m_out == "NOT_TRIGGERED"

    o = handle_moti_personal_request("EXECUTE_REAL_ORDER", confirmed=True)
    assert o["allowed"] is False and o["status"] == "EXECUTION_UNAUTHORIZED"


def test_section98_fixtures_f_g_capital_survival_and_gates() -> None:
    f = certify_strategy_gate(False, -0.05, -0.15, 100, True)
    assert f["certified"] is False
    g = evaluate_35_acceptance_gates({"G07": True, "G14_prospective": False})
    assert g["status"] == "MANUAL_SIGNAL_NOT_READY"
    assert g["real_execution_authorized"] is False

    surv = simulate_capital_survival_mc(100.0, np.array([1.2, -1.0, -0.8, 0.5, -1.0, 1.5, -1.0]), n_sims=200, seed=42)
    assert surv["status"] == "OK"
    assert 0.0 <= surv["ruin_probability"] <= 1.0


def test_registry_zero_unclassified_and_60_artifacts_exist() -> None:
    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reg = json.loads((docs_dir / "PHASE_55_MASTER_DEPENDENCY_REGISTRY.json").read_text(encoding="utf-8"))
    assert reg["unclassified_dependencies"] == 0
    assert reg["total_unique_dependencies"] >= 50

    msg = format_moti_phase55_summary({"total_deps": 55, "import_verified_deps": 37, "newly_installed_deps": 7, "acceptance_status": "MANUAL_SIGNAL_NOT_READY"})
    assert msg.startswith("Hi Vishesh!")
    assert "live trading remains disabled" in msg.lower()

    artifacts = list(docs_dir.glob("PHASE_55_*"))
    assert len(artifacts) >= 60, f"Expected >= 60 Phase 55 artifacts, found {len(artifacts)}"
    for fp in artifacts:
        assert fp.stat().st_size > 80, f"Artifact too small: {fp.name}"

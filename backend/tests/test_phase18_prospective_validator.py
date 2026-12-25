"""Deterministic unit tests for Phase 18 Prospective Validation Engine."""

from __future__ import annotations

import sqlite3

from app.crypto_futures.prospective_validator import (
    PROSPECTIVE_VERSION,
    SAFETY_LOCK,
    build_frozen_hashes,
    build_moti_prospective_summary,
    canonical_opportunity_key,
    classify_economic_outcome,
    compute_prospective_metrics,
    create_campaign,
    detect_config_mutation,
    ensure_prospective_schema,
    evaluate_checkpoints,
    evaluate_phase17_entry_gate,
    is_strictly_prospective,
    plan_sample_size,
    record_settlement_idempotent,
    transition_campaign_status,
)


def _hashes() -> dict[str, str]:
    return build_frozen_hashes(
        strategies={"v": 1},
        models={"v": 1},
        feature_schema=["open", "close"],
        calibration={"method": "PLATT"},
        entry_policy={"type": "next_open"},
        exit_policy={"min_rr": 1.80},
        risk_config=SAFETY_LOCK,
        execution_assumptions={"fee_bps": 10.0},
    )


def test_safety_lock_and_phase17_entry_gate() -> None:
    assert PROSPECTIVE_VERSION == "cf-prospective-validator-v18.0.0"
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["demo_readiness"] == "NOT_READY_FOR_DEMO"
    assert SAFETY_LOCK["real_account_verdict"] == "NOT_READY_FOR_LIVE"
    assert SAFETY_LOCK["target_status"] == "TARGET_NOT_ACHIEVED"

    gate_empty = evaluate_phase17_entry_gate({"strategy_summaries": [{"strategy_id": "A", "classification": {"classification": "REJECTED_COST_FRAGILITY"}}]})
    assert gate_empty["gate_status"] == "NO_ELIGIBLE_CHALLENGER"
    assert gate_empty["allowed_campaign_type"] == "EXPLORATORY_SHADOW"

    gate_ok = evaluate_phase17_entry_gate({"strategy_summaries": [{"strategy_id": "B", "classification": {"classification": "FROZEN_PROSPECTIVE_CHALLENGER"}}]})
    assert gate_ok["gate_status"] == "ELIGIBLE_CHALLENGER_AVAILABLE"
    assert gate_ok["allowed_campaign_type"] == "FROZEN_PROSPECTIVE"


def test_campaign_lifecycle_boundary_and_idempotent_settlement() -> None:
    conn = sqlite3.connect(":memory:")
    ensure_prospective_schema(conn)
    h = _hashes()
    camp = create_campaign(
        conn,
        campaign_name="Test Exploratory",
        campaign_type="EXPLORATORY_SHADOW",
        campaign_status="WAITING_FOR_ELIGIBLE_CHALLENGER",
        status_reason="No challenger",
        git_commit="abc123",
        dataset_reference="live",
        frozen_hashes=h,
        evaluation_start_timestamp="2026-12-25T05:00:00+00:00",
    )
    cid = camp["campaign_id"]

    # Historical entry before start boundary MUST be rejected
    assert is_strictly_prospective("2026-12-25T04:59:59+00:00", "2026-12-25T05:00:00+00:00") is False
    rej = record_settlement_idempotent(
        conn,
        campaign_id=cid,
        campaign_start_utc="2026-12-25T05:00:00+00:00",
        position_id="pos-old",
        opportunity_id="opp-1",
        event_cluster_id="cl-1",
        symbol="BTCUSDT",
        timeframe="H1",
        direction="LONG",
        strategy_id="CF_MEAN_REVERSION",
        entry_timestamp_utc="2026-12-25T04:00:00+00:00",
        exit_timestamp_utc="2026-12-25T05:10:00+00:00",
        gross_pnl_r=2.0,
        cost_r=0.1,
    )
    assert rej["accepted"] is False
    assert rej["reason"] == "HISTORICAL_BEFORE_PROSPECTIVE_START"

    # Prospective entry accepted once, duplicate detected on retry
    s1 = record_settlement_idempotent(
        conn,
        campaign_id=cid,
        campaign_start_utc="2026-12-25T05:00:00+00:00",
        position_id="pos-new-1",
        opportunity_id=canonical_opportunity_key("BTCUSDT", "H1", "LONG", "CF_MEAN_REVERSION", "2026-12-25T05"),
        event_cluster_id="cl-2",
        symbol="BTCUSDT",
        timeframe="H1",
        direction="LONG",
        strategy_id="CF_MEAN_REVERSION",
        entry_timestamp_utc="2026-12-25T05:05:00+00:00",
        exit_timestamp_utc="2026-12-25T06:00:00+00:00",
        gross_pnl_r=2.0,
        cost_r=0.1,
    )
    assert s1["accepted"] is True and s1["duplicate"] is False and s1["outcome"] == "WIN"

    s2 = record_settlement_idempotent(
        conn,
        campaign_id=cid,
        campaign_start_utc="2026-12-25T05:00:00+00:00",
        position_id="pos-new-1",
        opportunity_id="opp-dup",
        event_cluster_id="cl-2",
        symbol="BTCUSDT",
        timeframe="H1",
        direction="LONG",
        strategy_id="CF_MEAN_REVERSION",
        entry_timestamp_utc="2026-12-25T05:05:00+00:00",
        exit_timestamp_utc="2026-12-25T06:00:00+00:00",
        gross_pnl_r=2.0,
        cost_r=0.1,
    )
    assert s2["accepted"] is True and s2["duplicate"] is True

    # Transition check
    tr = transition_campaign_status(conn, cid, "PAUSED", "Manual pause test")
    assert tr["campaign_status"] == "PAUSED"
    conn.close()


def test_mutation_detection_metrics_checkpoints_and_moti() -> None:
    h1 = _hashes()
    h2 = dict(h1)
    h2["exit_policy_hash"] = "tampered"
    mut = detect_config_mutation(h1, h2)
    assert mut["mutated"] is True
    assert mut["changed_keys"] == ["exit_policy_hash"]
    assert mut["recommended_status"] == "PAUSED"

    assert classify_economic_outcome(0.005, tolerance_r=0.01) == "BREAKEVEN"
    assert classify_economic_outcome(0.5, tolerance_r=0.01) == "WIN"
    assert classify_economic_outcome(-0.5, tolerance_r=0.01) == "LOSS"

    # Primary win rate includes BREAKEVEN in denominator
    recs = [
        {"outcome": "WIN", "net_r": 2.0, "event_cluster_id": f"c{i}"} for i in range(8)
    ] + [
        {"outcome": "LOSS", "net_r": -1.0, "event_cluster_id": "c8"},
        {"outcome": "BREAKEVEN", "net_r": 0.0, "event_cluster_id": "c9"},
    ]
    m = compute_prospective_metrics(recs)
    assert m["primary_win_rate_pct"] == 80.0
    assert m["secondary_wl_win_rate_pct"] == 88.89
    assert m["observed_target_status"] == "INSUFFICIENT_INDEPENDENT_EVIDENCE"

    cps = evaluate_checkpoints(35)
    assert cps[0]["status"] == "CHECKPOINT_30_COMPLETE"
    assert cps[1]["status"] == "VALIDATION_PENDING"

    ssp = plan_sample_size(p0=0.80, p1=0.85, alpha=0.05, power=0.80, design_effect=1.5)
    assert ssp["required_independent_events"] > 300
    assert ssp["required_raw_positions_adjusted"] >= ssp["required_independent_events"]

    moti = build_moti_prospective_summary(
        campaign_status="WAITING_FOR_ELIGIBLE_CHALLENGER",
        prospective_metrics=compute_prospective_metrics([]),
        historical_resolved=130,
        historical_win_rate_pct=44.62,
    )
    assert moti.startswith("Hi Vishesh!")
    assert "44.62%" in moti
    assert "TARGET_NOT_ACHIEVED" in moti

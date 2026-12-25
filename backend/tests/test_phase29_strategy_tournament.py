"""Deterministic unit tests for Phase 29 Strategy Tournament & Holding Engine."""

from __future__ import annotations

import sqlite3

from app.core.strategy_tournament_engine import (
    SAFETY_LOCK,
    TOURNAMENT_VERSION,
    build_moti_strategy_summary,
    can_reactivate_strategy,
    ensure_tournament_schema,
    rank_tournament_entries,
    register_tournament_run,
    resolve_directional_conflict,
    select_holding_period_policy,
    strategy_config_hash,
)


def test_safety_lock_holding_conflict_and_reactivation() -> None:
    assert TOURNAMENT_VERSION == "cf-strategy-tournament-v29.0.0"
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["min_reward_risk"] == 1.80

    h_norm = select_holding_period_policy("H1", vol_ratio=1.0)
    h_high = select_holding_period_policy("H1", vol_ratio=2.5)
    assert h_high["max_hold_hours"] < h_norm["max_hold_hours"]
    assert h_norm["entry_expiry_hours"] < h_norm["max_hold_hours"]

    assert resolve_directional_conflict([{"direction": "LONG"}, {"direction": "SHORT"}])["final_direction"] == "WAIT"
    assert resolve_directional_conflict([{"direction": "LONG"}])["final_direction"] == "LONG"
    assert resolve_directional_conflict([{"direction": "SELL"}])["final_direction"] == "SHORT"
    assert resolve_directional_conflict([])["final_direction"] == "WAIT"

    assert can_reactivate_strategy("SUSPENDED")["allowed"] is False
    assert can_reactivate_strategy("SUSPENDED", root_cause_fixed=True, independent_validation_passed=True, governance_approved=True)["allowed"] is True

    h1 = strategy_config_hash({"a": 1, "b": 2})
    h2 = strategy_config_hash({"b": 2, "a": 1})
    assert h1 == h2


def test_tournament_ranking_persistence_and_moti() -> None:
    entries = [
        {"label": "A|LONG", "trades": 100, "expectancy_1x_r": -0.05, "expectancy_2x_r": -0.15, "max_dd_r": 20.0},
        {"label": "B|SHORT", "trades": 100, "expectancy_1x_r": 0.12, "expectancy_2x_r": 0.04, "max_dd_r": 12.0},
        {"label": "C|LONG", "trades": 5, "expectancy_1x_r": 1.5, "expectancy_2x_r": 1.2, "max_dd_r": 1.0},
    ]
    ranked = rank_tournament_entries(entries, min_trades=30)
    assert ranked[0]["label"] == "B|SHORT"
    assert ranked[0]["eligible_challenger"] is True
    assert ranked[0]["score_is_probability"] is False
    assert ranked[-1]["eligible_challenger"] is False

    conn = sqlite3.connect(":memory:")
    ensure_tournament_schema(conn)
    rec = register_tournament_run(conn, dataset_ref="test_ds", ranked_entries=ranked)
    assert rec["eligible_count"] == 1
    assert rec["best_candidate"] == "B|SHORT"
    assert conn.execute("SELECT COUNT(*) FROM cf_strategy_tournament_runs").fetchone()[0] == 1
    conn.close()

    moti = build_moti_strategy_summary(total_candidates=14, eligible_count=0, best_label="CF_MEAN_REVERSION|SHORT", best_exp_1x=0.02, best_horizon_h=24)
    assert moti.startswith("Hi Vishesh!")
    assert "14" in moti and "24h" in moti and "disabled" in moti

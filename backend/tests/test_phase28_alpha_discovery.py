"""Deterministic unit tests for Phase 28 Automated Alpha & Factor Discovery Engine."""

from __future__ import annotations

import sqlite3

import numpy as np
import pytest

from app.core.alpha_discovery_engine import (
    ALPHA_ENGINE_VERSION,
    SAFETY_LOCK,
    build_moti_alpha_summary,
    compute_factor_ic,
    compute_factor_quantiles,
    detect_redundant_pairs,
    ensure_alpha_schema,
    evaluate_safe_expression,
    register_factor,
)


def test_safety_lock_and_safe_expression_sandbox() -> None:
    assert ALPHA_ENGINE_VERSION == "cf-alpha-discovery-v28.0.0"
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["min_reward_risk"] == 1.80

    v = {"a": np.array([1.0, 2.0, 3.0]), "b": np.array([0.0, 2.0, 4.0])}
    out = evaluate_safe_expression("pdiv(a, b)", v)
    assert out[0] == 0.0 and out[1] == 1.0 and out[2] == 0.75

    out2 = evaluate_safe_expression("mul(neg(a), plog(b))", v)
    assert np.all(np.isfinite(out2))

    # Unsafe expressions MUST be rejected
    for bad in (
        "__import__('os').system('echo hi')",
        "a.__class__",
        "open('secret')",
        "eval('1+1')",
        "unknown_var + 1",
    ):
        with pytest.raises(ValueError):
            evaluate_safe_expression(bad, v)

    # Depth limit enforced
    with pytest.raises(ValueError):
        evaluate_safe_expression("abs(neg(abs(neg(abs(neg(a))))))", v, max_depth=4)


def test_ic_quantiles_redundancy_registry_and_moti() -> None:
    rng = np.random.default_rng(28)
    x = rng.normal(0, 1.0, 200)
    y = 0.4 * x + rng.normal(0, 0.9, 200)

    ic = compute_factor_ic(x, y)
    assert ic["status"] == "OK"
    assert ic["spearman_ic"] > 0.2

    qs = compute_factor_quantiles(x, y, q=5)
    assert len(qs) == 5
    assert qs[-1]["mean_fwd_return_pct"] > qs[0]["mean_fwd_return_pct"]

    red = detect_redundant_pairs({"f1": x, "f2": x * 2.0, "f3": rng.normal(0, 1.0, 200)}, threshold=0.85)
    assert len(red) == 1 and red[0]["factor_a"] == "f1" and red[0]["factor_b"] == "f2"

    conn = sqlite3.connect(":memory:")
    ensure_alpha_schema(conn)
    r = register_factor(
        conn, factor_name="MOM_6H", factor_version="v1", factor_family="MOMENTUM",
        mathematical_expression="ret6", research_hypothesis="6h cont",
        research_status="HISTORICALLY_PROMISING", ic_spearman=0.03, fdr_q_value=0.01,
    )
    assert r["research_status"] == "HISTORICALLY_PROMISING"
    assert conn.execute("SELECT COUNT(*) FROM cf_factor_registry").fetchone()[0] == 1
    conn.close()

    moti = build_moti_alpha_summary(factors_tested=30, fdr_significant=12, best_factor_name="EMA_GAP (24h)", best_ic=-0.03776, best_auc=0.5133)
    assert moti.startswith("Hi Vishesh!")
    assert "30" in moti and "12" in moti and "disabled" in moti

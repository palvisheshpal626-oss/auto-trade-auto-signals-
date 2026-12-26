"""Tests for shared Trade Win Probability Service & MOTI integration."""
from __future__ import annotations

from app.core.moti_assistant_core import answer_moti_query
from app.crypto_futures.trade_win_probability_service import (
    evaluate_trade_win_probability,
    get_probability_universe_summary,
)


def test_real_artifact_loads_bounded_outcomes_and_stays_honest():
    s = get_probability_universe_summary()
    rows = s["rows"]
    assert len(rows) >= 6
    assert s["execution_allowed"] is False
    for r in rows:
        if r["experimental_win_prob_pct"] is not None:
            w = r["experimental_win_prob_pct"]
            l = r["experimental_loss_prob_pct"]
            be = r["experimental_breakeven_prob_pct"]
            assert 0.0 <= w <= 100.0
            assert 0.0 <= l <= 100.0
            assert 0.0 <= be <= 100.0
            assert abs((w + l + be) - 100.0) <= 0.1
            # Below 34.6% breakeven and unvalidated strategy => MUST NOT claim validated!
            assert r["is_validated"] is False
            assert r["trade_win_prob_pct"] is None
            assert r["validation_status"] == "EXPERIMENTAL_NOT_VALIDATED"


def test_stale_market_data_rejects_probability():
    r = evaluate_trade_win_probability(symbol="SOLUSDT", direction="SHORT", is_fresh=False)
    assert r["trade_win_prob_pct"] is None
    assert r["experimental_win_prob_pct"] is None
    assert r["unavailable_reason"] == "STALE_MARKET_DATA"


def test_unknown_symbol_reports_model_unavailable():
    r = evaluate_trade_win_probability(symbol="NONEXISTENTUSDT", direction="LONG", is_fresh=True)
    assert r["trade_win_prob_pct"] is None
    assert r["unavailable_reason"] == "MODEL_UNAVAILABLE"


def test_moti_win_probability_query_is_grounded():
    ans = answer_moti_query("What is the chance of winning SOLUSDT SHORT?")
    txt = ans.get("response_text") or ""
    assert txt.count("Hi Vishesh!") == 1
    assert "experimental" in txt.lower() or "not validated" in txt.lower()
    assert "76.40" not in txt

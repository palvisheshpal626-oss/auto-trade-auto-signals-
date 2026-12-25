"""Acceptance Tests for AI High-Confidence Opportunity Hunter (80% Calibrated Gate)."""

from __future__ import annotations

import pytest
from app.opportunities.hunter import (
    OpportunityHunterConfig,
    compute_probability_band_cohorts,
    evaluate_80pct_gate,
)


def _base_candidate(**overrides):
    cand = {
        "symbol": "EURUSD",
        "direction": "BUY",
        "selected_strategy": "SESS_LDN_01",
        "signal_freshness_sec": 10.0,
        "quant_intelligence": {
            "data_valid": True,
            "calibration_status": "CALIBRATED",
            "model_version": "meta_rf_sigmoid_v1",
            "calibrated_probability": 0.84,
            "raw_probability": 0.81,
            "expected_net_value_r": 0.45,
            "regime": "STRONG_UPTREND",
            "regime_compatible": True,
            "training_audit": {"labeled_examples": 60},
        },
    }
    for k, v in overrides.items():
        if k == "quant_intelligence":
            cand["quant_intelligence"].update(v)
        else:
            cand[k] = v
    return cand


def test_80pct_gate_blocks_uncalibrated_below_threshold_negative_env_and_stale() -> None:
    cfg = OpportunityHunterConfig()
    assert cfg.min_calibrated_win_probability == 0.80
    assert cfg.auto_execute_demo is False
    assert cfg.live_execution_enabled is False
    assert cfg.execution_mode == "MT5_DEMO"

    # 1. Passing candidate
    ok = evaluate_80pct_gate(_base_candidate(), cfg)
    assert ok.passed is True
    assert ok.decision == "HIGH_CONFIDENCE_QUALIFIED"

    # 2. Uncalibrated model -> ABSTAIN
    uncal = evaluate_80pct_gate(
        _base_candidate(quant_intelligence={"calibration_status": "UNCALIBRATED", "calibrated_probability": None}),
        cfg,
    )
    assert uncal.passed is False
    assert uncal.decision == "ABSTAIN"

    # 3. Calibrated below 80% -> REJECT
    low_p = evaluate_80pct_gate(_base_candidate(quant_intelligence={"calibrated_probability": 0.78}), cfg)
    assert low_p.passed is False
    assert low_p.decision == "REJECT"

    # 4. >= 80% but negative Expected Net Value -> REJECT
    neg_env = evaluate_80pct_gate(_base_candidate(quant_intelligence={"expected_net_value_r": -0.15}), cfg)
    assert neg_env.passed is False
    assert neg_env.decision == "REJECT"

    # 5. Regime mismatch -> REJECT
    reg_bad = evaluate_80pct_gate(_base_candidate(quant_intelligence={"regime_compatible": False}), cfg)
    assert reg_bad.passed is False

    # 6. Insufficient sample -> ABSTAIN
    small_n = evaluate_80pct_gate(_base_candidate(quant_intelligence={"training_audit": {"labeled_examples": 12}}), cfg)
    assert small_n.passed is False
    assert small_n.decision == "ABSTAIN"

    # 7. Expired signal -> REJECT
    stale = evaluate_80pct_gate(_base_candidate(signal_freshness_sec=999.0), cfg)
    assert stale.passed is False


def test_probability_band_cohort_reliability() -> None:
    records = [{"calibrated_probability": 0.82, "net_r": 1.5} for _ in range(18)] + [
        {"calibrated_probability": 0.82, "net_r": -1.0} for _ in range(4)
    ]
    bands = compute_probability_band_cohorts(records)
    b80 = next(b for b in bands if b["band"] == "80-85%")
    assert b80["observations"] == 22
    assert b80["wins"] == 18
    assert b80["losses"] == 4
    assert b80["empirical_win_rate_pct"] == 81.82
    assert b80["status"] == "RELIABLE"


def test_aapu_arkk_not_classified_as_forex() -> None:
    from app.market_data.models import InstrumentCategory
    from app.market_data.normalizer import classify_symbol

    for sym, path in [
        ("AAPU", "Stocks\\NASDAQ\\AAPU"),
        ("AAPD", "Stocks\\NASDAQ\\AAPD"),
        ("ARKK", "ETF\\ARKK"),
        ("BTCL", "Nasdaq\\ETF\\BTCL"),
        ("BTCZ", "Nasdaq\\ETF\\BTCZ"),
        ("BTCO", "Nasdaq\\ETF\\BTCO"),
        ("BTCW", "Nasdaq\\ETF\\BTCW"),
        ("BITQ", "Nasdaq\\ETF\\BITQ"),
        ("AIYY", "Nasdaq\\ETF\\AIYY"),
    ]:
        assert classify_symbol(sym, path, "USD", "USD") == InstrumentCategory.OTHER
    assert classify_symbol("EURUSD", "Forex\\Majors", "EUR", "USD") == InstrumentCategory.FOREX
    assert classify_symbol("BTCUSD", "Crypto\\BTCUSD", "BTC", "USD") == InstrumentCategory.CRYPTO


@pytest.mark.asyncio
async def test_prepare_demo_order_cannot_bypass_80pct_hunter_gate() -> None:
    from types import SimpleNamespace
    from app.api.opportunity_routes import DemoOrderPayload, prepare_best_demo_order
    from app.opportunities.models import GlobalScanResult, OpportunityCandidate, SignalClassification

    cand = OpportunityCandidate(
        symbol="AAPU",
        category="OTHER",
        direction="SELL",
        signal_class=SignalClassification.STRONG_SELL,
        timeframe="M15",
        score=87.87,
        selected_strategy="TF_01",
        entry_price=34.95,
        stop_loss=35.28,
        take_profit_1=34.45,
        quant_intelligence={
            "data_valid": True,
            "calibration_status": "UNCALIBRATED",
            "calibrated_probability": None,
            "raw_probability": 0.1477,
            "expected_net_value_r": -0.6365,
            "regime": "SIDEWAYS",
            "regime_compatible": False,
            "training_audit": {"labeled_examples": 150},
        },
    )
    scan = GlobalScanResult(
        scan_id="gscan-test-bypass",
        total_discovered=350,
        total_scanned=350,
        eligible_count=1,
        rejected_count=0,
        best_opportunity=cand,
        ranked_opportunities=[cand],
    )
    fake_opp = SimpleNamespace(
        latest_scan=scan,
        hunter_config=OpportunityHunterConfig(),
    )
    fake_exe = SimpleNamespace(settings=SimpleNamespace(execution_mode=SimpleNamespace(value="MT5_DEMO")))
    fake_services = SimpleNamespace(opportunities=fake_opp, execution=fake_exe)

    res = await prepare_best_demo_order(DemoOrderPayload(confirm=True), fake_services)
    assert res["approved"] is False
    assert res["executed"] is False
    assert res["blocking_rule_id"] == "HUNTER_80PCT_GATE_BLOCKED"
    assert len(res["reasons"]) >= 2

"""Phase 44: High-Speed Multi-Stage Market Scanner & Intelligence tests."""

from __future__ import annotations

from pathlib import Path

from app.core.phase44_scanner_engine import (
    SAFETY_LOCK,
    IncrementalATR,
    IncrementalEMA,
    IncrementalRSI,
    build_signal_contract,
    compute_market_breadth,
    filter_eligible_usdm_contracts,
    format_moti_phase44_summary,
    inspect_dual_drive_storage,
    resolve_directional_conflict,
)


def test_phase44_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_dual_drive_storage_check_non_destructive() -> None:
    st = inspect_dual_drive_storage()
    assert st["files_relocated"] is False
    assert st["E_drive"]["free_gb"] > 0
    assert st["C_drive"]["free_gb"] > 0


def test_filter_eligible_usdm_contracts() -> None:
    meta = [
        {"symbol": "BTCUSDT", "contractType": "PERPETUAL", "status": "TRADING", "quoteAsset": "USDT"},
        {"symbol": "ETHUSDT", "contractType": "PERPETUAL", "status": "TRADING", "quoteAsset": "USDT"},
        {"symbol": "BTCUSDT_260327", "contractType": "CURRENT_QUARTER", "status": "TRADING", "quoteAsset": "USDT"},
        {"symbol": "OLDUSDT", "contractType": "PERPETUAL", "status": "SETTLING", "quoteAsset": "USDT"},
        {"symbol": "BTCBUSD", "contractType": "PERPETUAL", "status": "TRADING", "quoteAsset": "BUSD"},
    ]
    res = filter_eligible_usdm_contracts(meta)
    assert res["discovered_count"] == 5
    assert res["eligible_count"] == 2
    assert res["eligible_symbols"] == ["BTCUSDT", "ETHUSDT"]
    assert res["excluded_by_reason"]["CONTRACT_CURRENT_QUARTER"] == 1
    assert res["excluded_by_reason"]["STATUS_SETTLING"] == 1
    assert res["excluded_by_reason"]["QUOTE_BUSD"] == 1


def test_market_breadth_accuracy() -> None:
    tickers = [
        {"symbol": "BTCUSDT", "priceChangePercent": "2.5", "quoteVolume": "1000"},
        {"symbol": "ETHUSDT", "priceChangePercent": "-1.0", "quoteVolume": "500"},
        {"symbol": "SOLUSDT", "priceChangePercent": "0.0", "quoteVolume": "200"},
    ]
    b = compute_market_breadth(tickers, {"BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"})
    assert b["eligible_count"] == 4
    assert b["observed_count"] == 3
    assert b["coverage_pct"] == 75.0
    assert b["advancing"] == 1
    assert b["declining"] == 1
    assert b["unchanged"] == 1


def test_incremental_indicators_match_math() -> None:
    ema = IncrementalEMA(span=3)
    assert ema.update(10.0) == 10.0
    assert abs(ema.update(12.0) - 11.0) < 1e-12

    rsi = IncrementalRSI(period=14)
    assert rsi.update(100.0) is None
    val = rsi.update(101.0)
    assert val == 100.0

    atr = IncrementalATR(period=14)
    assert atr.update(102.0, 98.0, 100.0) == 4.0
    assert atr.update(104.0, 100.0, 103.0) == 4.0


def test_signal_contract_preserves_direction_and_conflicts() -> None:
    rej = build_signal_contract(
        symbol="BTCUSDT",
        directional_bias="BULLISH",
        candidate_direction="LONG",
        technical_score=0.72,
        calibrated_probability=None,
        expected_net_r=-0.05,
        reward_risk=1.5,
        strategy_validated=False,
    )
    assert rej["directional_bias"] == "BULLISH"
    assert rej["candidate_direction"] == "LONG"
    assert rej["signal_decision"] == "WAIT"
    assert rej["qualification_status"] == "REJECTED"
    assert rej["calibrated_probability"] is None
    assert "CALIBRATION_UNAVAILABLE" in rej["rejection_reasons"]
    assert "STRATEGY_NOT_VALIDATED" in rej["rejection_reasons"]

    assert resolve_directional_conflict(0.55, 0.50, min_margin=0.15) == "WAIT"
    assert resolve_directional_conflict(0.80, 0.30, min_margin=0.15) == "LONG"
    assert resolve_directional_conflict(0.25, 0.70, min_margin=0.15) == "SHORT"


def test_moti_summary_and_all_49_reports() -> None:
    msg = format_moti_phase44_summary({
        "eligible_count": 500,
        "coverage_pct": 100.0,
        "p50_ms": 420.5,
        "e_free_gb": 24.54,
        "c_free_gb": 119.0,
    })
    assert msg.startswith("Hi Vishesh!")
    assert "500" in msg
    assert "100.0%" in msg
    assert "live trading remains disabled" in msg.lower()

    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_44_*.md"))
    assert len(reports) >= 49, f"Expected >= 49 Phase 44 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"

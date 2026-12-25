"""Automated tests for Phase 9: M12 Strategy Library, M13 Selector & M14 Voting."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.strategies.base import SignalValidator
from app.strategies.models import (
    SignalDirection,
    StrategyCategory,
    StrategyConfigUpdate,
    StrategySignal,
    StrategyValidationStatus,
)
from tests.test_m11_ai_agents_rag import _make_synthetic_candles


def test_signal_validator_rejects_invalid_sl_tp() -> None:
    now = datetime.now(UTC)
    bad_buy = StrategySignal(
        signal_id="SIG-BAD",
        strategy_id="TF_01",
        strategy_name="Test",
        strategy_version="1.0.0",
        category=StrategyCategory.TREND_FOLLOWING,
        symbol="EURUSD",
        timeframe="M15",
        direction=SignalDirection.BUY,
        strength=0.8,
        entry_reference=1.1000,
        stop_loss_reference=1.1050,  # invalid: SL above BUY entry
        take_profit_reference=1.1100,
        signal_timestamp_utc=now,
        data_timestamp_utc=now,
    )
    checked = SignalValidator.validate(bad_buy)
    assert checked.validation_status == "REJECTED"
    assert checked.rejection_reasons


def test_m12_m14_registry_selector_voting_and_apis(tmp_path: Path) -> None:
    cfg = Settings(
        SQLITE_PATH=str(tmp_path / "m12.db"),
        DUCKDB_PATH=str(tmp_path / "m12.duckdb"),
        PARQUET_DIR=str(tmp_path / "parquet"),
        LOG_DIR=str(tmp_path / "logs"),
        REDIS_ENABLED=False,
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        eng = client.app.state.services.strategies  # type: ignore[union-attr]
        candles = _make_synthetic_candles("EURUSD", count=160, drift=0.0008, spike_last=False)
        eng.ai_engine.chart_ta.market_data.fetch_candles = (  # type: ignore[method-assign]
            lambda symbol, tf="M15", count=250: {"valid_candles": candles}
        )

        # 1. Overview & 14 categories & 150+ strategies
        ov = client.get("/api/v1/strategies/overview").json()
        assert ov["total_categories"] == 14
        assert ov["total_registered"] >= 150
        assert ov["live_approved_count"] == 0
        for cat in StrategyCategory:
            assert ov["category_counts"][cat.value] >= 14

        # 2. Duplicate registration blocked
        tf01 = eng.registry.get("TF_01")
        assert tf01 is not None
        with pytest.raises(ValueError):
            eng.registry.register(tf01)

        # 3. Enable/Disable & Config update + Restore defaults
        assert (
            client.post("/api/v1/strategies/TF_01/disable").json()["strategy"]["enabled"] is False
        )
        assert client.post("/api/v1/strategies/TF_01/enable").json()["strategy"]["enabled"] is True

        cfg_upd = client.put(
            "/api/v1/strategies/TF_01/configuration",
            json={"parameters": {"sl_atr_mult": 2.0}},
        )
        assert cfg_upd.status_code == 200
        assert cfg_upd.json()["strategy"]["parameters"]["sl_atr_mult"] == 2.0

        bad_cfg = client.put(
            "/api/v1/strategies/TF_01/configuration",
            json={"parameters": {"sl_atr_mult": -1.0}},
        )
        assert bad_cfg.status_code == 400

        restored = eng.registry.update_configuration(
            "TF_01", StrategyConfigUpdate(restore_defaults=True)
        )
        assert restored is not None
        assert restored.parameters["sl_atr_mult"] == 1.5
        assert restored.validation_status == StrategyValidationStatus.UNTESTED

        # 4. Endpoints: list, categories, detail, metrics, config, leaderboard, comparison
        assert client.get("/api/v1/strategies").status_code == 200
        assert client.get("/api/v1/strategies/categories").status_code == 200
        assert client.get("/api/v1/strategies/TF_01").status_code == 200
        assert client.get("/api/v1/strategies/TF_01/metrics").json()["metrics"] == {}
        assert client.get("/api/v1/strategies/TF_01/configuration").status_code == 200
        assert client.get("/api/v1/strategies/leaderboard").status_code == 200
        assert client.get("/api/v1/strategies/comparison?ids=TF_01,SMC_01").json()["count"] == 2

        # 5. M13 Selector across regimes
        sel_up = eng.selector.select("EURUSD", "M15", "STRONG_UPTREND", 0.8, 0.85)
        assert sel_up.selected_count > 0
        sel_unc = eng.selector.select("EURUSD", "M15", "UNCERTAIN", 0.3, 0.3)
        assert sel_unc.selected_count < sel_up.selected_count

        assert client.get("/api/v1/selector/regime/EURUSD?timeframe=M15").status_code == 200
        assert client.get("/api/v1/selector/eligible/EURUSD?timeframe=M15").status_code == 200
        assert (
            client.post(
                "/api/v1/selector/evaluate", json={"symbol": "EURUSD", "timeframe": "M15"}
            ).status_code
            == 200
        )

        # 6. M14 Weighted Voting & TradeIntent
        vote_resp = client.post(
            "/api/v1/voting/evaluate", json={"symbol": "EURUSD", "timeframe": "M15"}
        )
        assert vote_resp.status_code == 200
        vb = vote_resp.json()
        assert vb["voting_result"]["correlation_status"] == "CATEGORY_CLUSTER_PENALTY_APPLIED"
        assert vb["trade_intent"]["requires_m18_risk_approval"] is True
        intent_id = vb["trade_intent"]["intent_id"]

        assert client.get("/api/v1/voting/latest/EURUSD").status_code == 200
        assert client.get("/api/v1/voting/history").json()["count"] >= 1
        assert client.get("/api/v1/strategies/signals").json()["count"] >= 1
        assert client.get("/api/v1/trade-intents").json()["count"] >= 1
        assert client.get(f"/api/v1/trade-intents/{intent_id}").status_code == 200

        # 7. Macro lockout forces NO_TRADE
        eng.ai_engine.news_macro.ingest_calendar_events(
            [
                {
                    "event_id": "EVT-LOCK-1",
                    "event_name": "US CPI YoY",
                    "currency": "USD",
                    "scheduled_at_utc": (
                        candles[-1].timestamp_utc + timedelta(minutes=10)
                    ).isoformat(),
                }
            ]
        )
        lock_vote = client.post(
            "/api/v1/voting/evaluate", json={"symbol": "EURUSD", "timeframe": "M15"}
        )
        assert lock_vote.status_code == 200
        assert lock_vote.json()["trade_intent"]["direction"] == SignalDirection.NO_TRADE

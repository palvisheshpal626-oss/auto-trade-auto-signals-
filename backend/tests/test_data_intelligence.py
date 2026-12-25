"""Tests for Multi-Source Market Data Intelligence Engine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.data_intelligence.engine import DataIntelligenceEngine
from app.data_intelligence.fusion import DataFusionEngine, FallbackEngine, normalize_symbol
from app.data_intelligence.models import (
    DataClassification,
    DataSourceRecord,
    NormalizedMarketRecord,
    SourceStatus,
)


def test_fusion_preserves_provenance_and_detects_divergence() -> None:
    fusion = DataFusionEngine(max_stale_sec=60.0, max_divergence_pct=1.0)
    now = datetime.now(UTC)
    mt5_rec = NormalizedMarketRecord(
        provider_id="mt5_broker_terminal",
        provider_name="MT5",
        original_symbol="BTCUSD",
        normalized_symbol=normalize_symbol("BTCUSD"),
        event_timestamp_utc=now,
        data_type="QUOTE",
        classification=DataClassification.BROKER_MT5,
        realtime_status="REALTIME",
        quality_score=1.0,
        quality_status="VALID",
        payload={"bid": 100000.0, "ask": 100010.0},
    )
    exch_rec = NormalizedMarketRecord(
        provider_id="binance_spot_public",
        provider_name="Binance",
        original_symbol="BTCUSDT",
        normalized_symbol=normalize_symbol("BTCUSDT"),
        event_timestamp_utc=now,
        data_type="QUOTE",
        classification=DataClassification.ACTUAL_EXCHANGE,
        realtime_status="REALTIME",
        quality_score=1.0,
        quality_status="VALID",
        payload={"bid": 102000.0, "ask": 102010.0},
    )
    res = fusion.compare_quotes("BTCUSDT", [exch_rec, mt5_rec])
    assert res["selected_provider"] == "mt5_broker_terminal"
    assert res["divergent"] is True
    assert res["divergence_pct"] > 1.5

    stale_rec = mt5_rec.model_copy(update={"event_timestamp_utc": now - timedelta(minutes=10)})
    validated_stale = fusion.validate_record(stale_rec)
    assert validated_stale.quality_status == "STALE"


def test_fallback_refuses_incompatible_delayed_substitution() -> None:
    fb = FallbackEngine()
    failed = DataSourceRecord(
        id="binance_spot_public",
        name="Binance",
        category="CRYPTO",
        api_url="https://data-api.binance.vision/api/v3",
        docs_url="https://developers.binance.com",
        data_types=["SPOT_TICKER"],
        supported_instruments=["BTCUSDT"],
        supported_markets=["CRYPTO_SPOT"],
        is_realtime=True,
        historical_available=True,
        auth_required=False,
        api_key_status="NONE_REQUIRED",
        rate_limit_desc="",
        free_plan_restrictions="",
        license_attribution="",
        classification=DataClassification.ACTUAL_EXCHANGE,
        status=SourceStatus.RATE_LIMITED,
    )
    delayed_only = failed.model_copy(
        update={
            "id": "coingecko_free",
            "is_realtime": False,
            "status": SourceStatus.HEALTHY,
        }
    )
    evt_none = fb.select_fallback(failed, [delayed_only], symbol="BTCUSDT", data_type="QUOTE")
    assert evt_none.status == "NO_COMPATIBLE_FALLBACK"

    realtime_ok = failed.model_copy(
        update={
            "id": "kraken_spot_public",
            "is_realtime": True,
            "status": SourceStatus.HEALTHY,
        }
    )
    evt_ok = fb.select_fallback(
        failed, [delayed_only, realtime_ok], symbol="BTCUSDT", data_type="QUOTE"
    )
    assert evt_ok.status == "SWITCHED"
    assert evt_ok.fallback_provider_id == "kraken_spot_public"


@pytest.mark.asyncio
async def test_live_provider_probes_and_dashboard_summary() -> None:
    eng = DataIntelligenceEngine()
    providers = await eng.probe_all()
    assert len(providers) >= 10
    summary = eng.get_dashboard_summary()
    assert summary["total_discovered_providers"] >= 10
    assert summary["healthy_providers"] >= 1
    assert len(summary["audit_log"]) >= 10

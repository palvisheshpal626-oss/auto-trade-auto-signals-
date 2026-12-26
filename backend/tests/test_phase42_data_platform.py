"""Phase 42: Advanced Historical Market Data & Quantitative Dataset Platform tests."""

from __future__ import annotations

import hashlib
import sqlite3
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from app.core.phase42_data_platform import (
    PROVIDER_CAPABILITIES,
    SAFETY_LOCK,
    aggregate_ohlcv_causal,
    build_binance_archive_url,
    count_independent_event_clusters,
    enqueue_download_job,
    evaluate_storage_gate,
    format_moti_data_summary,
    label_triple_barrier,
    register_dataset_manifest,
    validate_ohlcv_frame,
    verify_sha256_checksum,
)


def test_phase42_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_provider_registry_honest_l2_depth() -> None:
    ids = {p["provider_id"] for p in PROVIDER_CAPABILITIES}
    assert "BINANCE_USDM_PUBLIC" in ids
    assert "MT5_BROKER" in ids
    # No provider falsely claims historical L2 depth archive support
    for p in PROVIDER_CAPABILITIES:
        assert p["supports_historical_l2_depth"] is False


def test_storage_gate_blocks_low_disk() -> None:
    blocked = evaluate_storage_gate(24.54, 250.0, 900.0, 180.0, min_free_gb=30.0)
    assert blocked["allowed"] is False
    assert blocked["status"] == "STORAGE_BLOCKED"

    allowed = evaluate_storage_gate(50.0, 200.0, 600.0, 100.0, min_free_gb=30.0)
    assert allowed["allowed"] is True
    assert allowed["status"] == "ALLOWED"


def test_binance_archive_url_builder_and_checksum() -> None:
    k = build_binance_archive_url("LINEAR_PERPETUAL_FUTURES", "monthly", "klines", "btcusdt", "2026-11", interval="1h")
    assert k["url"] == "https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2026-11.zip"
    assert k["checksum_url"].endswith(".CHECKSUM")

    a = build_binance_archive_url("LINEAR_PERPETUAL_FUTURES", "monthly", "aggTrades", "ETHUSDT", "2026-11")
    assert a["url"] == "https://data.binance.vision/data/futures/um/monthly/aggTrades/ETHUSDT/ETHUSDT-aggTrades-2026-11.zip"

    with tempfile.TemporaryDirectory() as td:
        fp = Path(td) / "sample.bin"
        payload = b"binance-public-data-check"
        fp.write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        assert verify_sha256_checksum(fp, f"{digest}  sample.bin") is True
        assert verify_sha256_checksum(fp, "0" * 64) is False


def test_validate_ohlcv_and_causal_aggregation() -> None:
    good = pd.DataFrame({
        "timestamp_utc": pd.date_range("2026-12-01", periods=8, freq="1h", tz="UTC"),
        "open": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0],
        "high": [102.0, 103.0, 104.0, 105.0, 106.0, 107.0, 108.0, 109.0],
        "low": [99.0, 100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0],
        "close": [101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0, 108.0],
        "volume": [10.0] * 8,
        "is_closed": [True] * 8,
    })
    res = validate_ohlcv_frame(good)
    assert res["valid"] is True

    bad = good.copy()
    bad.loc[0, "high"] = 50.0  # invalid OHLC
    bad.loc[1, "volume"] = -5.0  # negative volume
    res_bad = validate_ohlcv_frame(bad)
    assert res_bad["valid"] is False
    assert res_bad["invalid_ohlc_rows"] == 1
    assert res_bad["negative_volume_rows"] == 1

    agg = aggregate_ohlcv_causal(good, rule="4h")
    assert len(agg) == 2
    assert float(agg.loc[0, "open"]) == 100.0
    assert float(agg.loc[0, "high"]) == 105.0
    assert float(agg.loc[0, "low"]) == 99.0
    assert float(agg.loc[0, "close"]) == 104.0
    assert float(agg.loc[0, "volume"]) == 40.0


def test_triple_barrier_conservative_ambiguity() -> None:
    amb = label_triple_barrier(
        "LONG", entry_price=100.0, stop_loss=98.0, take_profit=104.0,
        highs=np.array([105.0]), lows=np.array([97.0]), closes=np.array([101.0]), cost_r=0.05,
    )
    assert amb["label"] == "AMBIGUOUS"

    win = label_triple_barrier(
        "LONG", entry_price=100.0, stop_loss=98.0, take_profit=104.0,
        highs=np.array([101.0, 104.5]), lows=np.array([99.0, 100.5]), closes=np.array([100.5, 104.0]), cost_r=0.05,
    )
    assert win["label"] == "WIN"
    assert win["net_r"] == 1.95

    loss = label_triple_barrier(
        "SHORT", entry_price=100.0, stop_loss=102.0, take_profit=96.0,
        highs=np.array([102.5]), lows=np.array([99.0]), closes=np.array([101.5]), cost_r=0.05,
    )
    assert loss["label"] == "LOSS"
    assert loss["net_r"] == -1.05


def test_independent_clusters_and_sqlite_persistence() -> None:
    ts = np.array([0, 1000, 2000, 10 * 3600 * 1000, 11 * 3600 * 1000])
    assert count_independent_event_clusters(ts, cluster_gap_ms=4 * 3600 * 1000) == 2

    conn = sqlite3.connect(":memory:")
    m = register_dataset_manifest(
        conn, "ds-1", "1.0.0", "duckdb:cf_candles", "TRAINING", 5, "H1", 1000,
        "2025-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00", "VALID", "test", 50,
    )
    assert len(m["dataset_hash"]) == 64

    j = enqueue_download_job(
        conn, "job-1", "BINANCE_USDM_PUBLIC", "LINEAR_PERPETUAL_FUTURES", "BTCUSDT",
        "aggTrades", "2026-11", free_gb=24.54, estimated_compressed_mb=250.0,
        estimated_extracted_mb=900.0, estimated_parquet_mb=180.0, min_free_gb=30.0,
    )
    assert j["status"] == "STORAGE_BLOCKED"
    conn.close()


def test_moti_data_summary_grounded() -> None:
    msg = format_moti_data_summary({
        "total_candles": 612796,
        "free_gb": 24.54,
        "bulk_download_gate": "STORAGE_BLOCKED",
        "experiment_status": "NO_VERIFIED_ECONOMIC_IMPROVEMENT",
    })
    assert msg.startswith("Hi Vishesh!")
    assert "612,796" in msg
    assert "STORAGE_BLOCKED" in msg
    assert "Live trading remains disabled" in msg


def test_phase42_all_42_reports_exist() -> None:
    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_42_*.md"))
    assert len(reports) >= 42, f"Expected >= 42 Phase 42 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"

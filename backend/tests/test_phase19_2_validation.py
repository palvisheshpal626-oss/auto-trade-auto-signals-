"""Unit tests for Phase 19.2 validation, funding idempotency, rolling windows, and governance."""

from __future__ import annotations

from pathlib import Path

import duckdb

from app.crypto_futures.research_19_1 import _readiness_tier
from app.crypto_futures.research_19_2 import compute_rolling_windows, ingest_funding_rows_idempotent


def test_holdout_failed_classification_strict() -> None:
    # Phase 19.1 defect cases: positive OOS + positive stress, NEGATIVE holdout -> MUST be HOLDOUT_FAILED
    assert _readiness_tier(22, 0.2961, 0.2102, -0.3290) == "HOLDOUT_FAILED"
    assert _readiness_tier(35, 0.2389, 0.1998, -0.4126) == "HOLDOUT_FAILED"
    # Positive OOS + positive stress + positive holdout
    assert _readiness_tier(79, 0.0683, 0.0071, 0.0072) == "STRONGER_OOS_50PLUS"
    assert _readiness_tier(110, 0.12, 0.06, 0.08) == "ROBUST_OOS_100PLUS"
    assert _readiness_tier(32, 0.14, 0.09, 0.20) == "PRELIMINARY_OOS"


def test_funding_ingestion_schema_order_and_idempotency(tmp_path: Path) -> None:
    db = tmp_path / "funding_test.duckdb"
    con = duckdb.connect(str(db))
    try:
        con.execute(
            """
            CREATE TABLE cf_funding_history (
                symbol VARCHAR,
                funding_time_ms BIGINT,
                funding_rate DOUBLE,
                mark_price DOUBLE,
                fetched_at_utc TIMESTAMP,
                PRIMARY KEY (symbol, funding_time_ms)
            )
            """
        )
        raw = [
            {"fundingTime": 1700000000000, "fundingRate": "0.0001", "markPrice": "60000.5"},
            {"fundingTime": 1700028800000, "fundingRate": "-0.00005", "markPrice": ""},
        ]
        b1, a1 = ingest_funding_rows_idempotent(con, "BTCUSDT", raw)
        assert (b1, a1) == (0, 2)
        # Re-ingest exact same payload -> MUST NOT duplicate
        b2, a2 = ingest_funding_rows_idempotent(con, "BTCUSDT", raw)
        assert (b2, a2) == (2, 2)
    finally:
        con.close()


def test_rolling_windows_never_extrapolate() -> None:
    rows = [
        {"outcome": "WIN_TP2" if i < 5 else "LOSS_SL", "realized_net_r": 2.0 if i < 5 else -1.0}
        for i in range(13)
    ]
    rw = compute_rolling_windows(rows)
    assert rw["last_10"]["actual_sample"] == 10
    assert rw["last_10"]["sufficient_for_window"] is True
    assert rw["last_25"]["actual_sample"] == 13
    assert rw["last_25"]["sufficient_for_window"] is False
    assert rw["last_100"]["actual_sample"] == 13
    assert rw["last_100"]["sufficient_for_window"] is False

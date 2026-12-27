"""Tests for canonical venue key normalization and atomic idempotency."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.crypto_futures.canonical_dedup import (
    claim_event_once,
    count_idempotency_keys,
    to_canonical_venue_key,
)


def test_legacy_and_canonical_map_identically():
    legacy = to_canonical_venue_key("BTCUSDT")
    canon = to_canonical_venue_key("BINANCE_USDM:PERPETUAL:BTCUSDT")
    assert legacy == canon == "BINANCE_USDM:PERPETUAL:BTCUSDT"


def test_concurrent_claims_and_restart_idempotency(tmp_path: Path):
    db = tmp_path / "dedup.db"
    # 12 threads racing between legacy and canonical forms for same event
    symbols = ["BTCUSDT", "BINANCE_USDM:PERPETUAL:BTCUSDT"] * 6
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(
            pool.map(
                lambda s: claim_event_once("SIGNAL_EVAL", s, "H1", "1798344000000", db_path=db),
                symbols,
            )
        )
    wins = [r for r in results if r[0] is True]
    assert len(wins) == 1
    assert wins[0][1] == "BINANCE_USDM:PERPETUAL:BTCUSDT"

    # Simulated restart: new connection sees existing key -> False
    again, vk = claim_event_once("SIGNAL_EVAL", "btcusdt", "h1", "1798344000000", db_path=db)
    assert again is False
    assert vk == "BINANCE_USDM:PERPETUAL:BTCUSDT"

    stats = count_idempotency_keys(db_path=db)
    assert stats["total"] == 1
    assert stats["by_scope"]["SIGNAL_EVAL"] == 1

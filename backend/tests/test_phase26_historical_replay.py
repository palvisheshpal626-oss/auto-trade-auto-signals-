"""Deterministic unit tests for Phase 26 Historical Data & Market Replay Engine."""

from __future__ import annotations

import sqlite3

import numpy as np

from app.core.historical_replay_engine import (
    REPLAY_ENGINE_VERSION,
    SAFETY_LOCK,
    MarketReplayClock,
    build_moti_data_summary,
    check_disk_quota,
    ensure_historical_schema,
    is_safe_archive_member,
    normalize_timestamp_ms,
    record_dataset_manifest,
    triple_barrier_label,
    validate_order_book_update,
    verify_prefix_invariance,
)
from app.crypto_futures.strategies import _ema_arr


def test_safety_lock_archive_paths_and_timestamps() -> None:
    assert REPLAY_ENGINE_VERSION == "cf-historical-replay-v26.0.0"
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["min_reward_risk"] == 1.80

    # Zip-slip / path traversal prevention
    assert is_safe_archive_member("BTCUSDT-1h-2026-01.csv") is True
    assert is_safe_archive_member("klines/BTCUSDT.csv") is True
    assert is_safe_archive_member("../evil.csv") is False
    assert is_safe_archive_member("C:\\Windows\\system32\\cmd.exe") is False
    assert is_safe_archive_member("/etc/passwd") is False

    assert normalize_timestamp_ms(1700000000, unit="s") == 1_700_000_000_000
    assert normalize_timestamp_ms(1700000000123, unit="ms") == 1_700_000_000_123
    assert normalize_timestamp_ms(1700000000123000, unit="us") == 1_700_000_000_123

    q = check_disk_quota(".", min_free_gb=0.0, planned_download_gb=0.0)
    assert q["allowed"] is True
    q_block = check_disk_quota(".", min_free_gb=999999.0, planned_download_gb=0.0)
    assert q_block["allowed"] is False and q_block["status"] == "PAUSED_LOW_DISK_QUOTA"


def test_order_book_triple_barrier_and_prefix_invariance() -> None:
    assert validate_order_book_update(prev_update_id=10, first_update_id=11, final_update_id=12, best_bid=100.0, best_ask=101.0, bid_qty=1.0, ask_qty=1.0)["valid"] is True
    assert validate_order_book_update(prev_update_id=10, first_update_id=9, final_update_id=10, best_bid=100.0, best_ask=101.0, bid_qty=1.0, ask_qty=1.0)["action"] == "DROP_DUPLICATE"
    assert validate_order_book_update(prev_update_id=10, first_update_id=15, final_update_id=16, best_bid=100.0, best_ask=101.0, bid_qty=1.0, ask_qty=1.0)["action"] == "RESYNC_SNAPSHOT"
    assert validate_order_book_update(prev_update_id=10, first_update_id=11, final_update_id=12, best_bid=102.0, best_ask=101.0, bid_qty=1.0, ask_qty=1.0)["reason"] == "CROSSED_OR_LOCKED_BOOK"

    # Conservative SL-before-TP tie-break on ambiguous candle
    highs = np.array([100.0, 120.0, 100.0])
    lows = np.array([100.0, 80.0, 100.0])
    closes = np.array([100.0, 100.0, 100.0])
    tb = triple_barrier_label(entry_price=100.0, highs=highs, lows=lows, closes=closes, entry_idx=1, direction="LONG", sl_dist=5.0, tp_dist=10.0)
    assert tb["outcome"] == "SL" and tb["label"] == 0

    arr = np.linspace(100.0, 150.0, 120)
    inv = verify_prefix_invariance(arr, lambda s: _ema_arr(s, 21), prefix_len=80)
    assert inv["invariant"] is True
    inv_bad = verify_prefix_invariance(arr, lambda s: s - np.mean(s), prefix_len=80)
    assert inv_bad["invariant"] is False


def test_replay_clock_manifest_and_moti() -> None:
    clock = MarketReplayClock(timestamps_ms=[1000, 2000, 3000])
    assert clock.step() == 1000
    clock.paused = True
    assert clock.step() is None
    clock.paused = False
    assert clock.step() == 2000
    clock.reset(0)
    assert clock.current_ts_ms() == 1000

    conn = sqlite3.connect(":memory:")
    ensure_historical_schema(conn)
    m = record_dataset_manifest(conn, name="btc_eth_h1", source_hash="abc", feature_version="v1", label_version="v1", row_count=1000)
    assert m["inspection_status"] == "PREVIOUSLY_INSPECTED"
    assert conn.execute("SELECT COUNT(*) FROM cf_dataset_manifests").fetchone()[0] == 1
    conn.close()

    moti = build_moti_data_summary(total_candles=430423, free_disk_gb=4.53, prefix_invariant=True, best_auc=0.5609)
    assert moti.startswith("Hi Vishesh!")
    assert "430,423" in moti
    assert "0.5609" in moti

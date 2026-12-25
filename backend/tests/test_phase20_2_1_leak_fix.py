"""Unit tests for Phase 20.2.1 River delayed-feedback leakage repair & duplicate prevention."""

from __future__ import annotations

from app.crypto_futures.intelligence_20_2_1 import DelayedFeedbackRiverQueue


def test_river_delayed_queue_blocks_concurrent_future_labels() -> None:
    q = DelayedFeedbackRiverQueue()
    f = {"adx14": 25.0, "rvol": 1.4}

    # Concurrent trade 1 enters at t=100, exits at t=500 (label=1)
    q.predict_and_enqueue(sample_id="t1", entry_ts_ms=100, exit_ts_ms=500, features=f, label=1)
    assert q.total_learned == 0
    assert q.pending_count() == 1

    # Concurrent trade 2 enters at t=200 (BEFORE t1 exits at t=500!) -> MUST NOT learn t1!
    q.predict_and_enqueue(sample_id="t2", entry_ts_ms=200, exit_ts_ms=600, features=f, label=0)
    assert q.total_learned == 0
    assert q.pending_count() == 2

    # Duplicate sample_id blocked
    q.predict_and_enqueue(sample_id="t1", entry_ts_ms=250, exit_ts_ms=500, features=f, label=1)
    assert q.duplicates_blocked == 1

    # Trade 3 enters at t=550 -> ONLY t1 (exit=500 <= 550) should be flushed and learned!
    q.predict_and_enqueue(sample_id="t3", entry_ts_ms=550, exit_ts_ms=900, features=f, label=1)
    assert q.total_learned == 1
    assert q.pending_count() == 2

    # Flush all at t=1000
    assert q.flush_ready(1000) == 2
    assert q.total_learned == 3
    assert q.pending_count() == 0

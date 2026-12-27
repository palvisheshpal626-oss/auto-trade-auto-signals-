"""Tests for zero-limit FullUniverseBatchScanner (>=100/batch, 15,000+ scaling, pause/resume, cycle wrap)."""
from __future__ import annotations

from pathlib import Path

from app.crypto_futures.full_universe_batch_scanner import (
    classify_instrument_category,
    get_full_scan_status,
    run_next_batch,
    set_scan_status,
    start_full_scan,
)


def test_minimum_batch_size_enforced_and_15k_scaling(tmp_path: Path):
    db = tmp_path / "scan15k.db"
    u = [f"COIN{i}USDT" for i in range(15000)]
    st = start_full_scan(category="ALL CRYPTO", batch_size=20, duration_mode="UNLIMITED", restart=True, db_path=db, universe_override=u)
    assert st["batch_size"] == 100  # enforced minimum 100!
    assert st["total_eligible"] == 15000
    assert st["total_batches"] == 150

    b1 = run_next_batch(db_path=db, universe_override=u)
    assert b1["current_batch"] == 1
    assert b1["batch_processed_count"] == 100
    assert b1["cursor_index"] == 100
    assert b1["markets_remaining"] == 14900

    # Pause blocks stepping; Resume continues from index 100 (NEVER resets to 0!)
    set_scan_status("PAUSED", db_path=db)
    paused = run_next_batch(db_path=db, universe_override=u)
    assert paused["skipped"] is True and paused["reason"] == "PAUSED"
    set_scan_status("RUNNING", db_path=db)
    b2 = run_next_batch(db_path=db, universe_override=u)
    assert b2["current_batch"] == 2
    assert b2["cursor_index"] == 200


def test_full_cycle_completion_and_auto_next_cycle(tmp_path: Path):
    db = tmp_path / "scan_cycle.db"
    u = [f"TOK{i}USDT" for i in range(250)]
    start_full_scan(category="ALL CRYPTO", batch_size=100, restart=True, db_path=db, universe_override=u)
    b1 = run_next_batch(db_path=db, universe_override=u)
    b2 = run_next_batch(db_path=db, universe_override=u)
    b3 = run_next_batch(db_path=db, universe_override=u)
    assert b1["cursor_index"] == 100
    assert b2["cursor_index"] == 200
    assert b3["cursor_index"] == 250
    assert b3["cycle_complete"] is True
    assert "Hi Vishesh!" in (b3["moti_message"] or "")

    # Next step automatically begins cycle 2
    c2b1 = run_next_batch(db_path=db, universe_override=u)
    assert c2b1["cycle_number"] == 2
    assert c2b1["current_batch"] == 1
    assert c2b1["cursor_index"] == 100


def test_category_classification_separates_stocks_metals_fx_crypto():
    assert classify_instrument_category("BTCUSDT") == "CRYPTO FUTURES"
    assert classify_instrument_category("NVDAUSDT") == "STOCKS"
    assert classify_instrument_category("XAUUSD") == "METALS"
    assert classify_instrument_category("EURUSD") == "FOREX"
    assert classify_instrument_category("CLUSDT") == "COMMODITIES"

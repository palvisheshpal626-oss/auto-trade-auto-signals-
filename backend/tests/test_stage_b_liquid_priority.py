"""Unit test: Stage B liquid priority picks missing first, then oldest, excluding illiquid."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.crypto_futures.engine import select_liquid_stage_b_priority


def test_liquid_priority_missing_then_oldest(tmp_path: Path):
    db = tmp_path / "test_stage_b.db"
    con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE cf_stage_a_quotes (symbol TEXT PRIMARY KEY, quote_volume_24h REAL)")
    con.execute("CREATE TABLE cf_symbol_analyses (symbol TEXT PRIMARY KEY, analyzed_at_utc TEXT)")
    con.executemany(
        "INSERT INTO cf_stage_a_quotes VALUES (?, ?)",
        [
            ("BTCUSDT", 500_000_000.0),
            ("ETHUSDT", 300_000_000.0),
            ("NEWLIQUSDT", 25_000_000.0),
            ("OLDLIQUSDT", 15_000_000.0),
            ("ILLIQUSDT", 500_000.0),
        ],
    )
    con.executemany(
        "INSERT INTO cf_symbol_analyses VALUES (?, ?)",
        [
            ("BTCUSDT", "2026-12-26T16:00:00+00:00"),
            ("ETHUSDT", "2026-12-26T15:00:00+00:00"),
            ("OLDLIQUSDT", "2026-12-26T10:00:00+00:00"),
        ],
    )
    con.commit()
    con.close()

    eligible = {"BTCUSDT", "ETHUSDT", "NEWLIQUSDT", "OLDLIQUSDT", "ILLIQUSDT"}
    picks = select_liquid_stage_b_priority(db, eligible, limit=3)
    assert picks == ["NEWLIQUSDT", "OLDLIQUSDT", "ETHUSDT"]
    assert "ILLIQUSDT" not in picks

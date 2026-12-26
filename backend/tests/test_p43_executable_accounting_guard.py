"""Regression guard: prevent NOT_TRIGGERED hypothetical rows from contaminating
executable economic win-rate / profit-factor calculations.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "sqlite" / "trading_system.db"


@pytest.mark.skipif(not DB_PATH.exists(), reason="trading_system.db absent")
def test_p43_executable_vs_hypothetical_separation() -> None:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT economic_outcome, net_r_1x FROM p43_settlement_ledger").fetchall()
    finally:
        conn.close()

    triggered = [float(r[1]) for r in rows if r[0] in ("WIN", "LOSS", "BREAK_EVEN") and r[1] is not None]
    not_trig = [float(r[1]) for r in rows if r[0] == "NOT_TRIGGERED" and r[1] is not None]

    # Exact historical invariants (never delete losses or mix hypotheticals)
    assert len(rows) == 190
    assert len(triggered) == 70
    assert len(not_trig) == 120

    # Executable-only net R must strictly exclude NOT_TRIGGERED rows
    wins = sum(r for r in triggered if r > 0)
    losses = abs(sum(r for r in triggered if r < 0))
    exec_sum_r = sum(triggered)
    exec_pf = wins / losses if losses > 0 else 0.0
    assert abs(exec_sum_r - (-1.0508)) < 0.01
    assert abs(exec_pf - 0.9248) < 0.01


@pytest.mark.skipif(not DB_PATH.exists(), reason="trading_system.db absent")
def test_zero_duplicate_predictions_and_open_fills() -> None:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "shadow_live_predictions" in tables:
            dup_pred = conn.execute(
                "SELECT COUNT(*) FROM (SELECT campaign_id, symbol, timeframe, candle_open_ms, COUNT(*) c "
                "FROM shadow_live_predictions GROUP BY 1,2,3,4 HAVING c > 1)"
            ).fetchone()[0]
            assert dup_pred == 0
        if "shadow_paper_positions" in tables:
            dup_open = conn.execute(
                "SELECT COUNT(*) FROM (SELECT symbol, COUNT(*) c FROM shadow_paper_positions "
                "WHERE state IN ('ENTRY_FILLED','POSITION_OPEN') GROUP BY 1 HAVING c > 1)"
            ).fetchone()[0]
            assert dup_open == 0
    finally:
        conn.close()

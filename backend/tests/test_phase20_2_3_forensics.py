"""Unit tests for Phase 20.2.3 non-overlapping signal reconciliation & percentile curve."""

from __future__ import annotations

import numpy as np

from app.crypto_futures.audit_20_2_3 import compute_percentile_curve, reconcile_all_signals
from app.persistence.sqlite_store import SQLiteStore


def test_reconcile_all_signals_zero_double_counting(tmp_path) -> None:
    db = tmp_path / "rec.db"
    sq = SQLiteStore(db)
    c = sq._connect()
    try:
        c.execute(
            "CREATE TABLE cf_signals (direction TEXT, lifecycle_state TEXT, outcome TEXT, strategy_id TEXT, timeframe TEXT)"
        )
        c.executemany(
            "INSERT INTO cf_signals VALUES (?,?,?,?,?)",
            [
                ("WAIT", "EXPIRED", "EXPIRED", "NONE", "M15"),
                ("LONG", "EXPIRED", "EXPIRED", "CF_TREND_FOLLOWING", "M15"),
                ("SHORT", "EXPIRED", "WIN_TP1", "CF_MOMENTUM", "M15"),
                ("LONG", "TP2_HIT", "WIN_TP2", "CF_VOL_EXPANSION", "M15"),
                ("SHORT", "SL_HIT", "LOSS_SL", "CF_MTF_CONFLUENCE", "M15"),
                ("LONG", "REJECTED", "UNRESOLVED", "CF_PULLBACK_CONTINUATION", "M15"),
                ("SHORT", "ACTIVE", "UNRESOLVED", "CF_MOMENTUM", "M15"),
            ],
        )
        c.commit()
    finally:
        c.close()
    res = reconcile_all_signals(db)
    assert res["total_signals"] == 7
    assert res["reconciled_sum_check"] is True
    assert res["wins"] == 2 and res["losses"] == 1
    assert res["tp1_then_expired_wins"] == 1
    assert res["expired_unresolved_directional"] == 1


def test_percentile_curve_monotonic() -> None:
    probs = np.linspace(0.1, 0.9, 200)
    y = (probs > 0.55).astype(np.int32)
    r = np.where(y == 1, 1.8, -1.0)
    pc = compute_percentile_curve(probs, y, r)
    assert [x["top_pct"] for x in pc] == [1, 5, 10, 20, 50, 100]
    assert pc[0]["expectancy_r"] >= pc[-1]["expectancy_r"]

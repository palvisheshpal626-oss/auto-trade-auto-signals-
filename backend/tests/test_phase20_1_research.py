"""Unit tests for Phase 20.1 forensic cohort stats, cluster counting & cost drag."""

from __future__ import annotations

import json
from pathlib import Path

from app.crypto_futures.research_20_1 import analyze_forward_cohorts
from app.persistence.sqlite_store import SQLiteStore


def test_analyze_forward_cohorts_clusters_and_cost_drag(tmp_path: Path) -> None:
    db = tmp_path / "p201.db"
    sq = SQLiteStore(db)
    c = sq._connect()
    try:
        c.execute(
            """
            CREATE TABLE cf_signals (
                signal_id TEXT PRIMARY KEY,
                instrument TEXT,
                timeframe TEXT,
                direction TEXT,
                strategy_id TEXT,
                outcome TEXT,
                realized_r REAL,
                realized_net_r REAL,
                rank_score REAL,
                closed_at_utc TEXT,
                payload_json TEXT
            )
            """
        )
        rows = [
            # 3 correlated simultaneous BTC losses -> 1 unique cluster!
            ("s1", "BTCUSDT", "M15", "LONG", "CF_PULLBACK_CONTINUATION", "LOSS_SL", -1.0, -1.18, 79.0, "2026-12-23T10:15:00Z", json.dumps({"market_regime": "UPTREND"})),
            ("s2", "BTCUSDT", "M15", "LONG", "CF_PULLBACK_CONTINUATION", "LOSS_SL", -1.0, -1.17, 79.5, "2026-12-23T10:15:10Z", json.dumps({"market_regime": "UPTREND"})),
            ("s3", "BTCUSDT", "M15", "LONG", "CF_PULLBACK_CONTINUATION", "LOSS_SL", -1.0, -1.19, 78.7, "2026-12-23T10:15:20Z", json.dumps({"market_regime": "UPTREND"})),
            ("s4", "ZECUSDT", "M15", "LONG", "CF_VOL_EXPANSION", "WIN_TP2", 2.5, 2.35, 68.5, "2026-12-22T21:45:00Z", json.dumps({"market_regime": "BREAKOUT"})),
            ("s5", "DOGEUSDT", "M15", "LONG", "CF_VOL_EXPANSION", "WIN_TP2", 2.4, 2.28, 68.0, "2026-12-22T21:30:00Z", json.dumps({"market_regime": "BREAKOUT"})),
            ("s6", "DOGEUSDT", "M15", "LONG", "CF_MOMENTUM", "WIN_TP2", 1.9, 1.76, 67.5, "2026-12-22T20:15:00Z", json.dumps({"market_regime": "BREAKOUT"})),
        ]
        c.executemany("INSERT INTO cf_signals VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        c.commit()
    finally:
        c.close()

    out = analyze_forward_cohorts(db)
    assert out["resolved_total"] == 6
    assert out["unique_symbol_timestamp_clusters"] == 4
    assert out["wins"] == 3 and out["losses"] == 3
    assert out["avg_loss_cost_drag_r"] > 0.17
    assert out["breakout_vs_other_table"]["fisher_exact_p"] is not None
    assert out["rank_mann_whitney_p"] is not None

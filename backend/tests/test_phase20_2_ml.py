"""Unit tests for Phase 20.2 calibration gate, event clustering, ECE, and ADWIN drift."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from app.crypto_futures.ml_phase20_2 import _ece_score, evaluate_forward_calibration_and_drift
from app.persistence.sqlite_store import SQLiteStore


def test_ece_score_bounds() -> None:
    y = np.array([0, 0, 1, 1])
    p_good = np.array([0.05, 0.1, 0.9, 0.95])
    p_bad = np.array([0.9, 0.9, 0.1, 0.1])
    assert _ece_score(y, p_good) < _ece_score(y, p_bad)


def test_forward_calibration_blocks_correlated_clusters_below_30(tmp_path: Path) -> None:
    db = tmp_path / "p202.db"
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
                realized_net_r REAL,
                rank_score REAL,
                closed_at_utc TEXT,
                payload_json TEXT
            )
            """
        )
        # 30 raw rows, but only 15 unique clusters -> MUST remain WIN_PROBABILITY_UNAVAILABLE!
        rows = []
        for i in range(30):
            cluster_min = f"{i // 2:02d}"
            out = "WIN_TP2" if i % 2 == 0 else "LOSS_SL"
            nr = 1.8 if out == "WIN_TP2" else -1.0
            rows.append((
                f"s{i}", "BTCUSDT", "M15", "LONG", "CF_MOMENTUM",
                out, nr, 60.0 + (i % 5), f"2026-12-23T10:{cluster_min}:00Z",
                json.dumps({"market_regime": "BREAKOUT" if out == "WIN_TP2" else "UPTREND"}),
            ))
        c.executemany("INSERT INTO cf_signals VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
        c.commit()
    finally:
        c.close()

    res = evaluate_forward_calibration_and_drift(db)
    assert res["resolved_total"] == 30
    assert res["independent_event_clusters"] == 15
    assert res["calibration"]["status"] == "WIN_PROBABILITY_UNAVAILABLE"
    assert res["breakout_vs_other"]["fisher_exact_p"] is not None

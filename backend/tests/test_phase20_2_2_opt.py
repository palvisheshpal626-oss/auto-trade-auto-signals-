"""Unit tests for Phase 20.2.2 quartile ranking audit."""

from __future__ import annotations

import numpy as np

from app.crypto_futures.optimizer_20_2_2 import compute_ranking_quartiles


def test_compute_ranking_quartiles_monotonic() -> None:
    rng = np.random.default_rng(7)
    probs = np.linspace(0.1, 0.9, 100)
    y = (probs > 0.5).astype(np.int32)
    net_r = np.where(y == 1, 1.8, -1.0) + rng.normal(0, 0.05, 100)
    qs = compute_ranking_quartiles(probs, y, net_r)
    assert len(qs) == 4
    assert qs[0]["quartile"] == "Q1" and qs[3]["quartile"] == "Q4"
    assert qs[3]["expectancy_r"] > qs[0]["expectancy_r"]

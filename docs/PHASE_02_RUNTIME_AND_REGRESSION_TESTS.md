# PHASE 02 — RUNTIME AND REGRESSION TESTS

- **Full 24-Suite `pytest` (`task-12952`):** **`94 passed, 0 failed, 31 warnings in 36.79s`** (single invocation across all 24 suites).
- **New Phase 02 Test Suite ([test_phase02_patterns.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_phase02_patterns.py)):** zero-range geometry, causal non-backdated swings, structure/S/R/trendlines, bull-trap + prefix-invariance replay, TA-Lib registry discovery.
- **Live `H1` Pattern Scan (`scratch/phase02_live_scan.json`, `2026-12-25T03:00Z`):** Executed on closed Binance Futures klines for `BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT`.
- **Prefix Invariance on DuckDB:** `prefix_invariant_pass = true` (`t=220`, `+60` future bars appended).

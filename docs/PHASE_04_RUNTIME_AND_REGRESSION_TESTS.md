# PHASE 04 — RUNTIME AND REGRESSION TESTS

- **Full 26-Suite `pytest` (`task-13029`):** **`100 passed, 0 failed, 31 warnings in 38.81s`** (single invocation across all 26 suites).
- **New Phase 04 Test Suite ([test_phase04_mtf.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_phase04_mtf.py)):** developing HTF candle exclusion (`as_of_sync_candles`), pullback vs strong alignment, safety locks.
- **As-Of Leakage Check on DuckDB:** **`as_of_leakage_free = true`** (`9,723 / 9,723` joins).
- **Live 5-Major `D1/H4/H1/M15` Scan (`scratch/phase04_live_mtf.json`):** Completed cleanly across `BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT`.

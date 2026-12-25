# PHASE 03 — RUNTIME AND REGRESSION TESTS

- **Full 25-Suite `pytest` (`task-12990`):** **`98 passed, 0 failed, 31 warnings in 29.83s`** (single invocation across all 25 suites).
- **New Phase 03 Test Suite ([test_phase03_smc.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_phase03_smc.py)):** FVG detection & fill tracking, BSL/SSL + EQH/EQL + sweep vs breakout, dealing range & OTE anchors, prefix-invariance & safety locks.
- **Prefix-Invariance on DuckDB (`BTCUSDT` H1 bar `240` + `60` future bars):** **`prefix_invariant_pass = true`**.
- **Live `H1` SMC Scan (`scratch/phase03_live_scan.json`, `2026-12-25T03:00Z`):** Verified on `BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT`.

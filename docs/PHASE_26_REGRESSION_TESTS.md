# Phase 26 Regression Tests

**Engine Version:** `cf-historical-replay-v26.0.0`
**Generated (UTC):** `2026-12-25T12:03:08.197335+00:00`
**DuckDB Candles:** **`430,423`** | **Duplicates:** **`0`** | **Invalid OHLC/Vol:** **`0`**
**Disk E: Free:** **`4.53 GB`** (quota guard `min_free_gb=2.0`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 27:** Not started automatically.


## Regression Suites
- New deterministic suite: `backend/tests/test_phase26_historical_replay.py` (3 test groups covering disk quota guard, zip-slip path safety, explicit timestamp normalization, order-book sequence/crossed-book validation, triple-barrier conservative SL-before-TP, prefix invariance, deterministic replay clock, SQLite dataset manifest, and grounded MOTI summary).
- Full 51-suite `pytest` regression: **`200 passed, 0 failed, 230 warnings in 81.89s`** (exit code `0`).

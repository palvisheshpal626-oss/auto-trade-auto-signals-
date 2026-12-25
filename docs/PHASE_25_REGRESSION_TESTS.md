# Phase 25 Regression Tests

**Engine Version:** `cf-trade-management-v25.0.0`
**Generated (UTC):** `2026-12-25T11:58:58.123558+00:00`
**Matched Entries Evaluated:** **`3,906`** (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT` H1, elapsed `2.21s`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 26:** Not started automatically.


## Regression Suites
- New deterministic suite: `backend/tests/test_phase25_trade_management.py` (3 test groups covering MFE/MAE/giveback, true economic BE, monotonic LONG/SHORT trailing, partial-exit dust rejection, stale-data/thesis-invalidated/giveback/time-exit decisions, schema creation, and grounded MOTI summary).
- Full 50-suite `pytest` regression: **`197 passed, 0 failed, 225 warnings in 85.41s`** (exit code `0`).

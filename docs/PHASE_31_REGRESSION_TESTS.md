# Phase 31 Regression Tests

**Engine Version:** `cf-smart-execution-v31.0.0`
**Generated (UTC):** `2026-12-25T12:36:44.009490+00:00`
**Live Symbols Verified:** **`5/5`** (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT` — public Binance Futures depth `limit=100`, read-only)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 32:** Not started automatically.


## Regression Suites
- New deterministic suite: `backend/tests/test_phase31_smart_execution.py` (2 comprehensive test groups covering empty/crossed book fail-closed handling, depth bands, imbalance, microprice, BUY/SELL depth-walking VWAP fill & insufficient-depth detection, entry deviation guard, liquidity-capped position sizing, implementation shortfall, and grounded MOTI summary).
- Full 55-suite `pytest` regression: **208 passed, 0 failed, 204 warnings in 75.71s** (exit code `0`).

# Phase 19 Regression Tests

**Verifier Version:** `cf-demo-execution-verifier-v19.0.0`
**Generated (UTC):** `2026-12-25T05:19:24.575481+00:00`
**Git Commit:** `ee7da87825521690ed9a9d3e069c76052e8577dc`
**MT5 DEMO Status:** **`MT5_DEMO_CONNECTED`** (`MetaQuotes-Demo`, `***3829`, `trade_mode=0`)
**Binance Futures DEMO Status:** **`BINANCE_DEMO_CREDENTIALS_REQUIRED`**
**DEMO Order Authorization:** **`DEMO_ORDER_AUTHORIZATION_REQUIRED`** (`0` orders submitted)
**Phase 18 Entry Gate:** **`PHASE_18_VALIDATION_PENDING`** (`p18-exploratory_-55c86881`)
**Safety Lock:** `live_trading_enabled = false`, `real_trading_authorized = false`, `auto_promotion_applied = false`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**


## Regression Suites
- New deterministic suite: `backend/tests/test_phase19_demo_execution.py` (3 comprehensive test groups covering LIVE blocking, cross-provider routing block, authorization token validation, 22-state execution machine, conservative Binance sizing, atomic risk reservations, error retry classification, trailing-stop monotonicity, economic breakeven, secret redaction, and grounded MOTI summary).
- Full 45-suite `pytest` regression: **`181 passed, 0 failed, 230 warnings in 79.18s`** (exit code `0`).

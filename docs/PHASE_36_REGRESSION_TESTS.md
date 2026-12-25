# Phase 36 Regression Tests

**Engine Version:** `cf-trading-journal-v36.0.0`
**Generated (UTC):** `2026-12-25T13:24:47.836685+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Binance Authenticated History:** **`AUTHENTICATION_REQUIRED`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 37:** Not started automatically.


New deterministic suite: `backend/tests/test_phase36_trading_journal.py` (`2 passed in 0.72s`: all 3 Section 82 Decimal fixtures, zero-denominator R-multiple guard, manual account creation, partial exits, over-closure guard, append-only corrections, CSV formula-injection sanitizer, mistake classification, and MOTI summary).

Combined Phase 21–36 deterministic regression (13 suites): **`35 passed, 0 failed in 2.72s`** (exit code `0`). Full repository M01–M24 + Phase 01–35 suite was previously verified at **`367 passed, 1 external net timeout`** in Phase 35.

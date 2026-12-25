# Phase 18 Regression Tests

**Validator Version:** `cf-prospective-validator-v18.0.0`
**Generated (UTC):** `2026-12-25T05:16:07.256006+00:00`
**Git Commit:** `e1d17339b73e298951b54e8abff5150df81141c3`
**Campaign ID:** `p18-exploratory_-55c86881` (`EXPLORATORY_SHADOW`)
**Campaign Status:** **`WAITING_FOR_ELIGIBLE_CHALLENGER`**
**Phase 17 Entry Gate:** **`NO_ELIGIBLE_CHALLENGER`**
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Demo Readiness:** **`NOT_READY_FOR_DEMO`**
**Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**


## Regression Suites
- New deterministic suite: `backend/tests/test_phase18_prospective_validator.py` (3 comprehensive test groups covering safety locks, Phase 17 `NO_ELIGIBLE_CHALLENGER` gate, start-boundary historical exclusion, exact-once settlement idempotency, mutation detection, primary win-rate denominator incl. breakeven, checkpoints, sample-size planning, and grounded MOTI summary).
- Full 44-suite `pytest` regression: **`178 passed, 0 failed, 222 warnings in 78.34s`** (exit code `0`).

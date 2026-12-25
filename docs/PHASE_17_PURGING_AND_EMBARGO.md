# Phase 17 — Purging & Embargo

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- `purge_bars = 48` (matching `max_hold_bars = 48` to eliminate label-overlap leakage between train and test folds).
- `embargo_bars = 24` (additional buffer after purge window).
- Enforced and unit-tested in `purged_walk_forward_splits()` inside `backend/app/crypto_futures/independent_validator.py`.

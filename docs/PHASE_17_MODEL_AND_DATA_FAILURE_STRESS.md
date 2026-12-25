# Phase 17 — Model & Data Failure Stress

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- Missing/empty candle arrays, NaN indicators, zero ATR, and degenerate risk distances fail closed inside `IndependentEventSimulator` (return empty trade list or skip bar without crashing).
- All safety flags remain locked (`shadow_mode=True`, `live_trading_enabled=False`).

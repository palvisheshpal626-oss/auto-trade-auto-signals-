# Phase 17 — Expected Return Validation

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- Because pooled OOS win rate is `32.1%` (below ~`39.65%` break-even at current cost/RR profile), expected net return is negative (`-0.066R`).
- Only `CF_MEAN_REVERSION` showed slightly positive `1.0x` expectancy (`+0.0245R`, `n=115`), which turned negative at `1.5x` (`-0.0411R`).

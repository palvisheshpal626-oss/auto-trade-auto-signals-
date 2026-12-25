# Phase 17 — Monte Carlo Results

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


Circular moving-block bootstrap (`block_size=5`, `iterations=500`, `seed=42`):

| Series | Trades | P05 Final R | P50 Final R | P95 Final R | P50 DD (R) | P95 DD (R) | P99 DD (R) | P95 Streak | P(Final>0) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Pooled (All 7) | 11649 | -1039.173 | -759.448 | -485.69 | 796.248 | 1064.631 | 1155.02 | 26 | 0.0% |
| CF_MEAN_REVERSION | 115 | -25.082 | 4.174 | 31.492 | 16.393 | 34.509 | 45.174 | 14 | 59.6% |

# Phase 32 Purged Walk-Forward Validation

**Engine Version:** `cf-directional-ml-v32.0.0`
**Generated (UTC):** `2026-12-25T12:44:32.079393+00:00`
**Dataset Hash:** `1fce5c93688fe172f9ea899a7d683e5bf9d5cb833177c6dff37c0e86e78f87ef`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (`74,653` pooled closed H1 rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Win-Rate Milestones:** **`TARGET_NOT_ACHIEVED`** | **Phase 33:** Not started automatically.


4 expanding chronological folds with `120`-row pooled embargo (~24h across 5 symbols):

| Fold | Train Rows | Test Rows | LGB LONG AUC | LGB SHORT AUC | ENS LONG AUC | ENS SHORT AUC |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 33,473 | 6,724 | 0.4887 | 0.4962 | 0.5039 | 0.5076 |
| 2 | 43,738 | 6,724 | 0.4668 | 0.4661 | 0.47 | 0.4734 |
| 3 | 54,003 | 6,724 | 0.475 | 0.5088 | 0.4759 | 0.5115 |
| 4 | 64,268 | 6,724 | 0.5655 | 0.5692 | 0.5823 | 0.5773 |

# Phase 32 Return Regression

**Engine Version:** `cf-directional-ml-v32.0.0`
**Generated (UTC):** `2026-12-25T12:44:32.079393+00:00`
**Dataset Hash:** `1fce5c93688fe172f9ea899a7d683e5bf9d5cb833177c6dff37c0e86e78f87ef`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (`74,653` pooled closed H1 rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Win-Rate Milestones:** **`TARGET_NOT_ACHIEVED`** | **Phase 33:** Not started automatically.


24h simple return regression across `26,896` OOS rows:

| Regressor | n_eval | MAE | RMSE | Spearman IC | p-value | Directional Agreement |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ridge` | 26896 | 0.022943 | 0.032619 | 0.02179 | 0.000351 | 0.5011 |
| `lightgbm` | 26896 | 0.022985 | 0.032474 | -0.00399 | 0.51295 | 0.4779 |

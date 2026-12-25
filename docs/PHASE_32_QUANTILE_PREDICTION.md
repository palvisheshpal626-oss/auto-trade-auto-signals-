# Phase 32 Quantile Prediction

**Engine Version:** `cf-directional-ml-v32.0.0`
**Generated (UTC):** `2026-12-25T12:44:32.079393+00:00`
**Dataset Hash:** `1fce5c93688fe172f9ea899a7d683e5bf9d5cb833177c6dff37c0e86e78f87ef`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (`74,653` pooled closed H1 rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Win-Rate Milestones:** **`TARGET_NOT_ACHIEVED`** | **Phase 33:** Not started automatically.


LightGBM quantile models (`Q10`, `Q50`, `Q90`) on 24h simple return:
- `Q10` empirical coverage: `0.1267`
- `Q50` empirical coverage: `0.5387`
- `Q90` empirical coverage: `0.9013`
- 80% interval coverage: `0.7745`
- Quantile crossing rate: `0.0001`

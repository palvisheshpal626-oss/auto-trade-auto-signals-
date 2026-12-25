# Phase 32 Feature Ablation

**Engine Version:** `cf-directional-ml-v32.0.0`
**Generated (UTC):** `2026-12-25T12:44:32.079393+00:00`
**Dataset Hash:** `1fce5c93688fe172f9ea899a7d683e5bf9d5cb833177c6dff37c0e86e78f87ef`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (`74,653` pooled closed H1 rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Win-Rate Milestones:** **`TARGET_NOT_ACHIEVED`** | **Phase 33:** Not started automatically.


Final-fold LightGBM LONG ablation across feature groups:

| Feature Group | Features | ROC-AUC (Fold 4 LONG) | BSS (Fold 4) |
| :--- | ---: | ---: | ---: |
| `price_action` | 9 | 0.5025 | 0.00932 |
| `technical` | 5 | 0.5496 | 0.01081 |
| `volatility` | 4 | 0.5316 | 0.00403 |
| `volume_flow` | 2 | 0.4949 | 0.01159 |
| `cross_market` | 3 | 0.4794 | -0.00697 |
| `combined_all` | 23 | 0.5655 | 0.02366 |

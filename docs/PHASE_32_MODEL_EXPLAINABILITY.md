# Phase 32 Model Explainability

**Engine Version:** `cf-directional-ml-v32.0.0`
**Generated (UTC):** `2026-12-25T12:44:32.079393+00:00`
**Dataset Hash:** `1fce5c93688fe172f9ea899a7d683e5bf9d5cb833177c6dff37c0e86e78f87ef`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (`74,653` pooled closed H1 rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Win-Rate Milestones:** **`TARGET_NOT_ACHIEVED`** | **Phase 33:** Not started automatically.


`shap 0.54.1` is installed. Split-importance diagnostics from Fold 4 LightGBM LONG:

| Feature | LightGBM Split Importance (Fold 4 LONG) |
| :--- | ---: |
| `btc_ret_24` | 226 |
| `ema_gap_26_72` | 215 |
| `vol_realized_72` | 212 |
| `vol_ratio_24_72` | 200 |
| `vol_realized_24` | 185 |
| `atr_pct_14` | 118 |
| `ema_gap_12_26` | 90 |
| `rel_strength_vs_btc_24` | 90 |
| `zscore_close_72` | 89 |
| `rsi_14` | 70 |
| `ret_24` | 58 |
| `zscore_close_24` | 45 |

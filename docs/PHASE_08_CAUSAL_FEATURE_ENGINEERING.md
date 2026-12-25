# Phase 08 — Causal Feature Engineering
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- All features use closed-bar ratios/percentages (no raw price levels) to prevent instrument-scale bias.
- Top `LGBM` features (POOLED): `[{'feature': 'chop14', 'importance': 103}, {'feature': 'adx14', 'importance': 102}, {'feature': 'log_ret_12', 'importance': 99}, {'feature': 'rsi14', 'importance': 99}, {'feature': 'rel_vol_20', 'importance': 96}, {'feature': 'upper_wick_ratio', 'importance': 94}]`.

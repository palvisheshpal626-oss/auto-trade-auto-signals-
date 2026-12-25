# Phase 08 — Transaction Cost Stress (`2.0x` = `30 bps`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- Every single **leakage-free** static classifier and regressor failed `2.0x` cost stress (`Top-20%`: `-0.0990R` to `-0.2800R` on `POOLED`).
- This confirms OHLCV-only signals do not yet clear realistic doubled transaction costs.

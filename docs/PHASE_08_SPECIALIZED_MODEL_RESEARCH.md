# Phase 08 — Specialized Model Research
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- Evaluated `LONG_SPECIALIZED`, `SHORT_SPECIALIZED`, and `POOLED_WITH_DIRECTION` on identical chronological splits.
- `POOLED_WITH_DIRECTION` `LOGISTIC_REG` was the **only** static classifier achieving positive `Top-20%` `1x` expectancy (`+0.0062R`, `38.88%` WR, `BSS +0.0011`), while turning negative at `2x` (`-0.0990R`).

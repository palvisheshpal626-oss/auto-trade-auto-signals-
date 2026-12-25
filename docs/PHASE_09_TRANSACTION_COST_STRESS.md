# Phase 09 — Transaction Cost Stress (`2.0x` = `30 bps`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-smart-entry-v9.0.0` | **Generated:** `2026-12-25T04:36:33.780769+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

| Variant | N | WR% | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|
| `A_raw_breakout_market` | 4002 | 35.15% | -0.1964R | 0.748 | -785.87R | 817.45R |
| `B_confirmed_strength_only` | 2170 | 35.52% | -0.1736R | 0.776 | -376.70R | 397.28R |
| `C_plus_anti_chase_guard` | 1104 | 36.18% | -0.1775R | 0.772 | -195.98R | 218.38R |
| `D_conservative_limit_retest` | 2972 | 33.04% | -0.2692R | 0.668 | -800.11R | 819.14R |

All 4 entry variants failed `2.0x` cost stress (`-0.1736R` to `-0.2692R`).

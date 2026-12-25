# Phase 09 — Entry Strategy Ablation (`1.0x` Cost = `15 bps`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-smart-entry-v9.0.0` | **Generated:** `2026-12-25T04:36:33.780769+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

| Variant | N | W | L | WR% | E[R] | PF | Total R | Max DD | Mean MAE |
|---|---|---|---|---|---|---|---|---|---|
| `A_raw_breakout_market` | 4002 | 1414 | 2566 | 35.53% | -0.0777R | 0.890 | -310.87R | 379.72R | 1.010R |
| `B_confirmed_strength_only` | 2170 | 775 | 1387 | 35.85% | -0.0565R | 0.919 | -122.57R | 161.30R | 1.017R |
| `C_plus_anti_chase_guard` | 1104 | 402 | 698 | 36.55% | -0.0527R | 0.925 | -58.15R | 103.48R | 1.011R |
| `D_conservative_limit_retest` | 2972 | 988 | 1968 | 33.42% | -0.1500R | 0.795 | -445.83R | 491.94R | 1.041R |

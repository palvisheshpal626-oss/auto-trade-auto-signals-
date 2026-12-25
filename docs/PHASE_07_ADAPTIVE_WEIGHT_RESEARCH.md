# Phase 07 — Adaptive Weight Research
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-adaptive-selector-v7.0.0` | **Generated:** `2026-12-25T04:29:20.174822+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE` | **80% Target:** `TARGET_NOT_ACHIEVED`


- Baseline static 8-component ranking weights documented and frozen.
- Causal rolling prior-expectancy gating (`D_causal_prior_exp_positive`, updating ONLY after `exit_j <= i`) cut `1.0x` max drawdown by **`81.0%`** (`1,414.41R` -> `268.82R`).

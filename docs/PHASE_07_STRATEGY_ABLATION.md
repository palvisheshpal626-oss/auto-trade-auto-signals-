# Phase 07 — Selector Benchmark & Ablation (`1.0x` Cost = `15 bps`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-adaptive-selector-v7.0.0` | **Generated:** `2026-12-25T04:29:20.174822+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE` | **80% Target:** `TARGET_NOT_ACHIEVED`


| Selector Policy | N | WR% | 95% Wilson CI | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|---|
| `A_all_ohlcv_candidates` | 17375 | 37.22% | [36.5%, 37.9%] | -0.0758R | 0.889 | -1317.10R | 1414.41R |
| `B_regime_compatible_only` | 11852 | 36.64% | [35.8%, 37.5%] | -0.0881R | 0.872 | -1044.12R | 1092.46R |
| `C_no_conflict_best_raw` | 14220 | 37.46% | [36.7%, 38.3%] | -0.0702R | 0.897 | -997.91R | 1073.75R |
| `D_causal_prior_exp_positive` | 4334 | 37.04% | [35.6%, 38.5%] | -0.0536R | 0.920 | -232.37R | 268.82R |

`D_causal_prior_exp_positive` improved expectancy by **`+29.3%`** (`-0.0758R` -> `-0.0536R`) and cut max DD by **`-81.0%`** (`1,414.41R` -> `268.82R`) while remaining negative net of costs.

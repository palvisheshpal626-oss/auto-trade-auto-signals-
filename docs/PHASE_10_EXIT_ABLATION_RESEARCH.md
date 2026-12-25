# Phase 10 — Dynamic Exit Ablation (`1.0x` Cost = `15 bps`, `n=4,003`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-intelligent-exit-v10.0.0` | **Generated:** `2026-12-25T04:40:37.884231+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

| Policy | N | W | L | WR% | E[R] | PF | Total R | Max DD | Mean Giveback |
|---|---|---|---|---|---|---|---|---|---|
| `FIXED_SL_TP` | 4003 | 1414 | 2567 | 35.52% | -0.0777R | 0.890 | -310.86R | 378.68R | 1.399R |
| `BREAK_EVEN_1R` | 4003 | 1026 | 2014 | 33.75% | -0.0864R | 0.845 | -345.99R | 381.45R | 1.307R |
| `ATR_TRAILING` | 4003 | 1517 | 2337 | 39.36% | -0.0921R | 0.823 | -368.51R | 401.69R | 1.232R |
| `PARTIAL_50_50_BE` | 4003 | 1466 | 2518 | 36.80% | -0.0658R | 0.905 | -263.55R | 332.55R | 1.575R |

Key finding: **`ATR_TRAILING` raised win rate to `39.36%` but WORSENED expectancy to `-0.0921R`**, while **`PARTIAL_50_50_BE`** delivered the best dynamic result (`-0.0658R`, `PF 0.905`, `DD 332.55R`).

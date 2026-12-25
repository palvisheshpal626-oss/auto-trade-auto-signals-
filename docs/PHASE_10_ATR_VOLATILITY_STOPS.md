# Phase 10 — ATR Stop-Width Ablation (`1.0x` Cost = `15 bps`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-intelligent-exit-v10.0.0` | **Generated:** `2026-12-25T04:40:37.884231+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

| Stop Width | N | WR% | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|
| `ATR_1.0x` | 4003 | 34.44% | -0.1449R | 0.811 | -580.02R | 586.77R |
| `ATR_1.5x` | 4003 | 35.52% | -0.0777R | 0.890 | -310.86R | 378.68R |
| `ATR_2.0x` | 4003 | 37.25% | -0.0494R | 0.923 | -197.89R | 244.47R |
| `ATR_2.5x` | 4003 | 39.91% | -0.0170R | 0.970 | -67.95R | 136.95R |

### `2.0x` Cost Stress (`30 bps`)
| Stop Width | N | WR% | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|
| `ATR_1.0x` | 4003 | 34.42% | -0.3216R | 0.635 | -1287.43R | 1288.95R |
| `ATR_1.5x` | 4003 | 35.14% | -0.1961R | 0.749 | -784.85R | 815.37R |
| `ATR_2.0x` | 4003 | 36.46% | -0.1383R | 0.801 | -553.59R | 578.26R |
| `ATR_2.5x` | 4003 | 38.70% | -0.0881R | 0.856 | -352.51R | 379.58R |

Wider stops (`ATR_2.5x`) slashed relative fee drag in R (`-0.1449R` at `1.0x` -> `-0.0170R` at `2.5x`) and cut max drawdown `-63.8%` (`378.68R` -> `136.95R`), while requiring proportionally smaller position sizes to keep monetary risk constant.

# Phase 09 — LONG vs SHORT Entry Results (`1.0x`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-smart-entry-v9.0.0` | **Generated:** `2026-12-25T04:36:33.780769+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

### LONG
| Variant | N | WR% | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|
| `A_raw_breakout_market` | 2049 | 35.49% | -0.0849R | 0.880 | -174.02R | 207.67R |
| `B_confirmed_strength_only` | 1104 | 34.79% | -0.0942R | 0.869 | -104.02R | 113.77R |
| `C_plus_anti_chase_guard` | 552 | 34.36% | -0.1232R | 0.830 | -68.03R | 72.41R |
| `D_conservative_limit_retest` | 1502 | 33.49% | -0.1580R | 0.785 | -237.31R | 254.28R |

### SHORT
| Variant | N | WR% | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|
| `A_raw_breakout_market` | 1953 | 35.57% | -0.0701R | 0.899 | -136.85R | 176.37R |
| `B_confirmed_strength_only` | 1066 | 36.95% | -0.0174R | 0.974 | -18.55R | 55.40R |
| `C_plus_anti_chase_guard` | 552 | 38.73% | +0.0179R | 1.027 | +9.88R | 42.30R |
| `D_conservative_limit_retest` | 1470 | 33.36% | -0.1419R | 0.804 | -208.52R | 241.37R |

**`SHORT` `C_plus_anti_chase_guard`** reached **`+0.0179R` (`PF 1.027`, `n=552`)** while `LONG` stayed negative (`-0.1232R`).

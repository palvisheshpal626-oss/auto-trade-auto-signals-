# Phase 06 — Transaction Cost Stress (`2.0x` = `30 bps`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


| Variant | N | WR% | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|
| `A_baseline_raw` | 3961 | 35.21% | -0.1958R | 0.749 | -775.63R | 802.86R |
| `B_plus_trend_regime` | 2241 | 34.45% | -0.1936R | 0.753 | -433.96R | 454.64R |
| `C_plus_no_choppy` | 2237 | 34.47% | -0.1932R | 0.753 | -432.08R | 452.77R |
| `D_plus_vol_filter` | 1674 | 33.27% | -0.2437R | 0.698 | -407.94R | 419.36R |

At `2.0x` cost stress, all tested breakout variants fail decisively (`-0.1932R` to `-0.2437R`).

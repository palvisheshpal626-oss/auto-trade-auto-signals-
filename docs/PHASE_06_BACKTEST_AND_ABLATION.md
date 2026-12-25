# Phase 06 — Backtest & Causal Ablation (`1.0x` Cost = `15 bps`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


| Variant | N | W | L | Flat | WR% | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|---|---|---|
| `A_baseline_raw` | 3961 | 1402 | 2537 | 22 | 35.59% | -0.0767R | 0.891 | -303.72R | 368.63R |
| `B_plus_trend_regime` | 2241 | 775 | 1459 | 7 | 34.69% | -0.0844R | 0.881 | -189.11R | 215.76R |
| `C_plus_no_choppy` | 2237 | 774 | 1456 | 7 | 34.71% | -0.0839R | 0.882 | -187.67R | 214.32R |
| `D_plus_vol_filter` | 1674 | 559 | 1110 | 5 | 33.49% | -0.1279R | 0.825 | -214.08R | 236.74R |

Honest conclusion: **Restricting raw breakouts to trend regimes reduced total loss and max drawdown (due to lower trade count) but did NOT achieve positive expectancy.** Dropping high-volatility/OOD bars (`D_plus_vol_filter`) *worsened* expectancy from `-0.0839R` to `-0.1279R`.

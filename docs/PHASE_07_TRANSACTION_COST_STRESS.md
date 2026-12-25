# Phase 07 — Transaction Cost Stress (`2.0x` = `30 bps`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-adaptive-selector-v7.0.0` | **Generated:** `2026-12-25T04:29:20.174822+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE` | **80% Target:** `TARGET_NOT_ACHIEVED`


### Selector Policies (`2.0x` Cost)
| Selector Policy | N | WR% | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|
| `A_all_ohlcv_candidates` | 17375 | 36.90% | -0.1938R | 0.745 | -3367.14R | 3410.09R |
| `B_regime_compatible_only` | 11852 | 36.30% | -0.2050R | 0.732 | -2430.10R | 2452.37R |
| `C_no_conflict_best_raw` | 14220 | 37.12% | -0.1871R | 0.752 | -2661.02R | 2683.74R |
| `D_causal_prior_exp_positive` | 4334 | 36.84% | -0.1438R | 0.802 | -623.27R | 644.82R |

### Strategy × Direction (`2.0x` Cost)
| Strategy \| Direction | N | WR% | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|
| `CF_BREAKOUT_RETEST|LONG` | 472 | 35.88% | -0.2336R | 0.709 | -110.27R | 116.19R |
| `CF_BREAKOUT_RETEST|SHORT` | 496 | 39.31% | -0.1039R | 0.859 | -51.52R | 61.12R |
| `CF_MEAN_REVERSION|LONG` | 4 | 25.00% | -0.5510R | 0.437 | -2.20R | 3.92R |
| `CF_MEAN_REVERSION|SHORT` | 9 | 33.33% | -0.4318R | 0.492 | -3.89R | 6.06R |
| `CF_MOMENTUM|LONG` | 1228 | 33.88% | -0.2982R | 0.633 | -366.20R | 367.36R |
| `CF_MOMENTUM|SHORT` | 1484 | 36.49% | -0.1901R | 0.750 | -282.05R | 299.73R |
| `CF_PULLBACK_CONTINUATION|LONG` | 1560 | 37.72% | -0.2297R | 0.711 | -358.32R | 359.06R |
| `CF_PULLBACK_CONTINUATION|SHORT` | 1919 | 35.04% | -0.2768R | 0.659 | -531.14R | 543.33R |
| `CF_RANGE_TRADING|LONG` | 175 | 31.43% | -0.4394R | 0.520 | -76.89R | 76.89R |
| `CF_RANGE_TRADING|SHORT` | 267 | 35.96% | -0.3643R | 0.592 | -97.28R | 103.39R |
| `CF_TREND_FOLLOWING|LONG` | 4248 | 37.13% | -0.1839R | 0.755 | -781.27R | 792.14R |
| `CF_TREND_FOLLOWING|SHORT` | 5221 | 38.04% | -0.1282R | 0.819 | -669.15R | 750.13R |
| `CF_VOL_EXPANSION|LONG` | 148 | 36.49% | -0.1775R | 0.771 | -26.27R | 31.00R |
| `CF_VOL_EXPANSION|SHORT` | 144 | 39.58% | -0.0743R | 0.895 | -10.71R | 37.74R |

At `2.0x` cost stress, **0/14** strategy-direction pairs and **0/4** selector policies remained profitable.

# Phase 07 — LONG and SHORT Separation (`1.0x` Cost = `15 bps`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-adaptive-selector-v7.0.0` | **Generated:** `2026-12-25T04:29:20.174822+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE` | **80% Target:** `TARGET_NOT_ACHIEVED`


| Strategy \| Direction | N | W | L | WR% | 95% Wilson CI | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|---|---|---|
| `CF_BREAKOUT_RETEST|LONG` | 472 | 170 | 301 | 36.09% | [31.9%, 40.5%] | -0.0952R | 0.867 | -44.95R | 53.99R |
| `CF_BREAKOUT_RETEST|SHORT` | 496 | 196 | 299 | 39.60% | [35.4%, 44.0%] | +0.0136R | 1.021 | +6.76R | 29.69R |
| `CF_MEAN_REVERSION|LONG` | 4 | 1 | 3 | 25.00% | [4.6%, 69.9%] | -0.4193R | 0.515 | -1.68R | 3.46R |
| `CF_MEAN_REVERSION|SHORT` | 9 | 3 | 6 | 33.33% | [12.1%, 64.6%] | -0.2948R | 0.611 | -2.65R | 5.09R |
| `CF_MOMENTUM|LONG` | 1228 | 419 | 807 | 34.18% | [31.6%, 36.9%] | -0.1713R | 0.765 | -210.34R | 212.40R |
| `CF_MOMENTUM|SHORT` | 1484 | 544 | 932 | 36.86% | [34.4%, 39.4%] | -0.0759R | 0.889 | -112.56R | 144.09R |
| `CF_PULLBACK_CONTINUATION|LONG` | 1560 | 590 | 970 | 37.82% | [35.4%, 40.2%] | -0.0806R | 0.886 | -125.73R | 140.52R |
| `CF_PULLBACK_CONTINUATION|SHORT` | 1919 | 675 | 1241 | 35.23% | [33.1%, 37.4%] | -0.1433R | 0.802 | -275.01R | 294.31R |
| `CF_RANGE_TRADING|LONG` | 175 | 55 | 120 | 31.43% | [25.0%, 38.6%] | -0.2749R | 0.657 | -48.11R | 48.11R |
| `CF_RANGE_TRADING|SHORT` | 267 | 96 | 171 | 35.96% | [30.4%, 41.9%] | -0.1764R | 0.770 | -47.09R | 54.54R |
| `CF_TREND_FOLLOWING|LONG` | 4248 | 1586 | 2647 | 37.47% | [36.0%, 38.9%] | -0.0693R | 0.898 | -294.48R | 358.69R |
| `CF_TREND_FOLLOWING|SHORT` | 5221 | 1999 | 3195 | 38.49% | [37.2%, 39.8%] | -0.0298R | 0.954 | -155.81R | 305.01R |
| `CF_VOL_EXPANSION|LONG` | 148 | 54 | 94 | 36.49% | [29.2%, 44.5%] | -0.0650R | 0.907 | -9.62R | 21.95R |
| `CF_VOL_EXPANSION|SHORT` | 144 | 57 | 86 | 39.86% | [32.2%, 48.0%] | +0.0289R | 1.045 | +4.16R | 28.62R |

Only **`CF_VOL_EXPANSION|SHORT`** (`+0.0289R`, `PF 1.045`, `n=144`) and **`CF_BREAKOUT_RETEST|SHORT`** (`+0.0136R`, `PF 1.021`, `n=496`) were positive at `1.0x` cost across the DuckDB universe. LONG and SHORT are strictly never mirrored.

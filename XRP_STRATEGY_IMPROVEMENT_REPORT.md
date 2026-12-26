# XRPUSDT Strategy Improvement Report (Exit Hysteresis Study)

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `a156d84`
**Data:** `15,009` real DuckDB `XRPUSDT` H1 bars | **Execution:** Conservative next-bar-open, **SL-FIRST**, `SL=3%`, `TP=6%`, `20 bps` RT, `max_hold=96`

## Exit-Hysteresis & Trailing-Stop Ablation

| Variant | Trades | Win Rate | Profit Factor | Cum Return | Max DD | Avg Hold (h) | Exit Breakdown | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| `BASE_SIG_EXIT` (frozen) | `48` | `45.83%` | `1.458` | `+26.27%` | `-13.22%` | `34.9` | `SL:12 TP:13 SIG:23` | `FROZEN_BASELINE` |
| `MIN_HOLD_24H` | `45` | `46.67%` | **`1.604`** | **`+35.91%`** | `-13.29%` | `39.0` | `SL:12 TP:14 SIG:18 TIME:1` | Exploratory |
| `PURE_SL3_TP6_NO_SIG_EXIT` | `44` | `43.18%` | `1.180` | `+10.57%` | `-23.50%` | `47.2` | `SL:23 TP:14 TIME:7` | Rejected (DD doubled) |
| `TRAIL_ARM2.5_DIST2.0_NO_SIG` | `45` | `60.00%` | `1.137` | `+5.84%` | `-14.30%` | `29.7` | `SL:39 TP:4 TIME:2` | Rejected (weak expectancy) |
| **`TRAIL_ARM3.0_DIST2.5_MIN24`** | `45` | **`60.00%`** | **`1.538`** | `+25.34%` | **`-9.84%`** | `29.3` | `SL:30 SIG:9 TP:6` | **Strongest exploratory candidate (NOT promoted)** |

*Honest quant caveat:* All results above are **exploratory historical** evaluations on previously inspected `XRPUSDT` H1 data. Neither `MIN_HOLD_24H` nor `TRAIL_ARM3.0_DIST2.5_MIN24` is promoted or certified until validated on fresh untouched/prospective shadow outcomes.

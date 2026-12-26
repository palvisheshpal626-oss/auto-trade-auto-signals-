# Multi-Timeframe Strategy Tournament (84 Tested Pairs)

**Generated UTC:** `2026-12-26T06:05:41.209479+00:00`  
**Baseline Commit:** `e09b79d` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (exploratory leads require prospective multi-regime validation before promotion)

**Summary:** `total_tested=84`, `positive_net_10bps=38`, `positive_net_20bps=35`, `survives_20bps_and_n30_wr50=14`.

| TF | Symbol | Strategy | OOS Ind N | Gross bps | Net 10bps | Net 20bps | Net 30bps | WR 10bps | PF 10bps | Survives 20bps+N30+WR50 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `D1` | `SOLUSDT` | `BREAKDOWN_SHORT` | 9 | 507.35 | 497.35 | 487.35 | 477.35 | 66.67% | 6.805 | `False` |
| `D1` | `BTCUSDT` | `BREAKDOWN_SHORT` | 9 | 330.8 | 320.8 | 310.8 | 300.8 | 55.56% | 2.962 | `False` |
| `D1` | `XRPUSDT` | `BREAKDOWN_SHORT` | 10 | 315.65 | 305.65 | 295.65 | 285.65 | 60.0% | 1.747 | `False` |
| `H1` | `SOLUSDT` | `BREAKOUT_LONG` | 15 | 257.92 | 247.92 | 237.92 | 227.92 | 66.67% | 8.352 | `False` |
| `D1` | `ETHUSDT` | `BREAKDOWN_SHORT` | 8 | 209.57 | 199.57 | 189.57 | 179.57 | 37.5% | 1.74 | `False` |
| `D1` | `BTCUSDT` | `TREND_CONT_SHORT` | 77 | 202.22 | 192.22 | 182.22 | 172.22 | 63.64% | 2.296 | `True` |
| `D1` | `ETHUSDT` | `TREND_CONT_SHORT` | 85 | 173.27 | 163.27 | 153.27 | 143.27 | 57.65% | 1.725 | `True` |
| `D1` | `BNBUSDT` | `TREND_CONT_SHORT` | 85 | 164.81 | 154.81 | 144.81 | 134.81 | 60.0% | 2.061 | `True` |
| `H4` | `XRPUSDT` | `BREAKOUT_LONG` | 10 | 153.6 | 143.6 | 133.6 | 123.6 | 50.0% | 1.683 | `False` |
| `D1` | `XRPUSDT` | `TREND_CONT_SHORT` | 107 | 148.06 | 138.06 | 128.06 | 118.06 | 60.75% | 1.542 | `True` |
| `D1` | `BNBUSDT` | `MEAN_REV_SHORT` | 19 | 145.42 | 135.42 | 125.42 | 115.42 | 52.63% | 1.909 | `False` |
| `H1` | `SOLUSDT` | `BREAKDOWN_SHORT` | 16 | 113.37 | 103.37 | 93.37 | 83.37 | 56.25% | 2.053 | `False` |
| `H4` | `ETHUSDT` | `MEAN_REV_SHORT` | 28 | 89.1 | 79.1 | 69.1 | 59.1 | 71.43% | 1.545 | `False` |
| `D1` | `BTCUSDT` | `MEAN_REV_SHORT` | 15 | 83.62 | 73.62 | 63.62 | 53.62 | 60.0% | 1.662 | `False` |
| `D1` | `SOLUSDT` | `TREND_CONT_SHORT` | 94 | 81.6 | 71.6 | 61.6 | 51.6 | 55.32% | 1.242 | `True` |

**Caveat:** Top `D1` `TREND_CONT_SHORT` candidates may reflect a bearish OOS regime; they are **exploratory leads only** and must pass multi-regime prospective SHADOW validation before promotion.

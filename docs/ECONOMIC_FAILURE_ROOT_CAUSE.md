# Economic Failure Root Cause — 70 Reconciled TIME_EXIT Outcomes

**Generated UTC:** `2026-12-26T06:05:41.209479+00:00`  
**Baseline Commit:** `e09b79d` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (exploratory leads require prospective multi-regime validation before promotion)

| Population | N | Wins | Losses | WR % | Total R | Avg R | Avg Win R | Avg Loss R | PF | Max DD R |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Gross** | 70 | 39 | 31 | 55.71% | 8.6166 | 0.1231 | 0.4443 | -0.2811 | 1.9889 | 1.8445 |
| **Net 1.0x** | 70 | 34 | 36 | 48.57% | -1.0508 | -0.015 | 0.3799 | -0.388 | 0.9248 | 4.7537 |
| **Net 2.0x** | 70 | 27 | 43 | 38.57% | -10.7182 | -0.1531 | 0.3446 | -0.4656 | 0.4647 | 11.4756 |
| **LONG (Net 1x)** | 55 | 24 | 31 | 43.64% | -3.1855 | -0.0579 | 0.3826 | -0.399 | 0.7425 | 4.3248 |
| **SHORT (Net 1x)** | 15 | 10 | 5 | 66.67% | 2.1347 | 0.1423 | 0.3735 | -0.3201 | 2.3339 | 0.9236 |

**Key Root Cause:** Transaction cost drag = **`9.6674 R`** across 70 trades (`0.1381 R`/trade), flipping a **`+8.6166 R` gross winner (`PF 1.9889`)** into **`-1.0508 R` net (`PF 0.9248`)**. Additionally, `LONG` (`n=55`, `PF 0.7425`) underperformed `SHORT` (`n=15`, `PF 2.3339`).

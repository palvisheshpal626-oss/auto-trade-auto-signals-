# Phase 26 Learning Curves

**Engine Version:** `cf-historical-replay-v26.0.0`
**Generated (UTC):** `2026-12-25T12:03:08.197335+00:00`
**DuckDB Candles:** **`430,423`** | **Duplicates:** **`0`** | **Invalid OHLC/Vol:** **`0`**
**Disk E: Free:** **`4.53 GB`** (quota guard `min_free_gb=2.0`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 27:** Not started automatically.


## Purged Chronological Learning Curve (`BTCUSDT` + `ETHUSDT` H1, `total=14,894`, `test=4,421`, `purge=48`, `test_WR=33.54%`)
| Train Frac | Train Samples | LR AUC | LR BSS | LGB AUC | LGB BSS |
| --- | --- | --- | --- | --- | --- |
| 0.2 | 2,085 | 0.5247 | -0.02374 | 0.5186 | -0.07032 |
| 0.4 | 4,170 | 0.5033 | -0.00557 | 0.5298 | -0.01681 |
| 0.6 | 6,255 | 0.5056 | -0.00298 | 0.5466 | 0.00381 |
| 0.8 | 8,340 | 0.5102 | -0.00484 | 0.5609 | 0.00556 |
| 1.0 | 10,425 | 0.5124 | -0.00662 | 0.5541 | 0.00385 |

More data improved `LightGBM` calibration from `BSS=-0.07032` (`n=2,085`) to **`BSS=+0.00556`** (`n=8,340`, **`AUC=0.5609`**). Still far below 60/70/80% economic win-rate targets (`TARGET_NOT_ACHIEVED`).

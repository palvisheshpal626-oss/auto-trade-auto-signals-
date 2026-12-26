# Multi-Timeframe ML Model Benchmark (LogReg vs LightGBM)

**Generated UTC:** `2026-12-26T06:05:41.209479+00:00`  
**Baseline Commit:** `e09b79d` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (exploratory leads require prospective multi-regime validation before promotion)

| TF | Symbol | Model | OOS N | OOS AUC | OOS Brier | Top-20% Gross bps | Top-20% Net 10bps |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| `H1` | `BTCUSDT` | `LogReg` | 4495 | 0.5473 | 0.2498 | -20.15 | -30.15 |
| `H1` | `BTCUSDT` | `LightGBM` | 4495 | 0.5253 | 0.2538 | -19.54 | -29.54 |
| `H1` | `ETHUSDT` | `LogReg` | 4495 | 0.5323 | 0.2493 | 25.0 | 15.0 |
| `H1` | `ETHUSDT` | `LightGBM` | 4495 | 0.5508 | 0.2471 | 50.29 | 40.29 |
| `H4` | `BTCUSDT` | `LogReg` | 1547 | 0.5428 | 0.251 | -40.28 | -50.28 |
| `H4` | `BTCUSDT` | `LightGBM` | 1547 | 0.5543 | 0.2509 | 8.23 | -1.77 |
| `H4` | `ETHUSDT` | `LogReg` | 1547 | 0.5728 | 0.2493 | -42.15 | -52.15 |
| `H4` | `ETHUSDT` | `LightGBM` | 1547 | 0.5129 | 0.2563 | -26.88 | -36.88 |
| `D1` | `BTCUSDT` | `LogReg` | 434 | 0.4488 | 0.2687 | -258.81 | -268.81 |
| `D1` | `BTCUSDT` | `LightGBM` | 434 | 0.5193 | 0.3267 | -187.44 | -197.44 |
| `D1` | `ETHUSDT` | `LogReg` | 434 | 0.4425 | 0.2564 | -306.25 | -316.25 |
| `D1` | `ETHUSDT` | `LightGBM` | 434 | 0.4375 | 0.2911 | -316.16 | -326.16 |

**Exploratory Lead:** `H1 ETHUSDT LightGBM` achieved `OOS AUC = 0.5508`, `Brier = 0.2471`, and `top20_net_10bps = +40.29 bps` (`n=4,495`). Not promoted until independent calibration & prospective SHADOW validation pass.

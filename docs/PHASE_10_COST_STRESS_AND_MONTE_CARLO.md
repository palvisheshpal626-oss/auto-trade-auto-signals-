# Phase 10 — Cost Stress (`2.0x`) & Block-Bootstrap Monte Carlo (`500` sims)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-intelligent-exit-v10.0.0` | **Generated:** `2026-12-25T04:40:37.884231+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

### Dynamic Exit (`2.0x` Cost = `30 bps`)
| Policy | N | W | L | WR% | E[R] | PF | Total R | Max DD | Mean Giveback |
|---|---|---|---|---|---|---|---|---|---|
| `FIXED_SL_TP` | 4003 | 1400 | 2584 | 35.14% | -0.1961R | 0.749 | -784.85R | 815.37R | 1.399R |
| `BREAK_EVEN_1R` | 4003 | 1025 | 2867 | 26.34% | -0.2048R | 0.683 | -819.98R | 842.04R | 1.307R |
| `ATR_TRAILING` | 4003 | 1357 | 2515 | 35.05% | -0.2105R | 0.647 | -842.50R | 858.39R | 1.232R |
| `PARTIAL_50_50_BE` | 4003 | 1453 | 2534 | 36.44% | -0.1842R | 0.760 | -737.54R | 773.00R | 1.575R |

### Block-Bootstrap Monte Carlo (`block_size = 10`)
- `FIXED_SL_TP`: terminal `p05=-440.26R`, `p50=-305.62R`, `p95=-160.84R`; max DD `p50=326.01R`, `p95=457.19R`.
- `PARTIAL_50_50_BE`: terminal `p05=-393.31R`, `p50=-251.83R`, `p95=-108.47R`; max DD `p50=284.8R`, `p95=418.05R`.

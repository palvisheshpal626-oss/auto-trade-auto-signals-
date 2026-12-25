# Phase 34 Final Acceptance Report

**Engine Version:** `cf-indep-validation-v34.0.0`
**Generated (UTC):** `2026-12-25T12:54:15.089091+00:00`
**Dataset Hash:** `57fe094b231b84baffe85651c11ec4b8c04855d6ad7188e840ce2facdb8d5c3c`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (real closed H1 candles, `2025-04-07` to `2026-12-25`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Validation Verdict:** **`ZERO_VALIDATED_STRATEGIES`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 35:** Not started automatically.


### Verdict
- **Technical acceptance:** `PASS` (independent causal evaluator, strategy freeze registry, walk-forward split, moving-block bootstrap Monte Carlo, DSR, cost/funding/ambiguity stress, certification gates, API, tests, 50 reports).
- **Performance acceptance:** **`ZERO_VALIDATED_STRATEGIES`** (`0/8` passed mandatory gates; `50/60/70/80%` milestones = `TARGET_NOT_ACHIEVED`; real-account verdict = `NOT_READY_FOR_LIVE`).

### Leaderboard
| Strategy | Hash | OOS n | OOS WR (95% CI) | OOS E[R] | OOS PF | OOS DD (R) | 1.0x Full E[R] | 1.5x | 2.0x | 3.0x | DSR | Certification |
| :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `RSI_MEAN_REVERSION_SHORT` | `e8b7fbc00bbc` | 310 | 0.4484 (0.3940–0.5040) | 0.0635 | 1.1168 | 13.9145 | -0.1011 | -0.1411 | -0.1811 | -0.2611 | 0.2914 | `INDEPENDENT_VALIDATION_FAILED` |
| `EMA_TREND_SHORT` | `cdbfe768b1e6` | 407 | 0.4545 (0.4068–0.5031) | -0.0106 | 0.9793 | 30.6876 | -0.0077 | -0.0477 | -0.0877 | -0.1677 | 0.0498 | `INDEPENDENT_VALIDATION_FAILED` |
| `VOL_EXPANSION_BREAKOUT_LONG` | `3f0d16dd5a09` | 536 | 0.4198 (0.3787–0.4620) | -0.0439 | 0.9208 | 38.2775 | -0.0163 | -0.0563 | -0.0963 | -0.1763 | 0.0102 | `INDEPENDENT_VALIDATION_FAILED` |
| `DONCHIAN_BREAKOUT_LONG` | `19fe8c2ef070` | 565 | 0.4035 (0.3639–0.4445) | -0.0611 | 0.8918 | 43.0128 | -0.0188 | -0.0588 | -0.0988 | -0.1788 | 0.0037 | `INDEPENDENT_VALIDATION_FAILED` |
| `VOL_EXPANSION_BREAKOUT_SHORT` | `a5c5512648d2` | 601 | 0.4027 (0.3642–0.4424) | -0.0717 | 0.8768 | 47.5729 | -0.1272 | -0.1672 | -0.2072 | -0.2872 | 0.0018 | `INDEPENDENT_VALIDATION_FAILED` |
| `DONCHIAN_BREAKOUT_SHORT` | `fd8f919d4aaa` | 645 | 0.3891 (0.3523–0.4273) | -0.0896 | 0.8506 | 64.4972 | -0.1068 | -0.1468 | -0.1868 | -0.2668 | 0.0004 | `INDEPENDENT_VALIDATION_FAILED` |
| `RSI_MEAN_REVERSION_LONG` | `c306b7c6893b` | 388 | 0.4098 (0.3620–0.4594) | -0.1038 | 0.8254 | 47.1939 | -0.1341 | -0.1741 | -0.2141 | -0.2941 | 0.0008 | `INDEPENDENT_VALIDATION_FAILED` |
| `EMA_TREND_LONG` | `7c8f4fd6fb87` | 407 | 0.3907 (0.3445–0.4389) | -0.1086 | 0.8076 | 48.4196 | -0.0746 | -0.1146 | -0.1546 | -0.2346 | 0.0004 | `INDEPENDENT_VALIDATION_FAILED` |

### Milestones
| Milestone | Target WR | Best OOS WR (95% CI) | Best OOS E[R] | Status |
| :--- | ---: | :--- | ---: | :--- |
| `50pct` | 0.50 | 0.4484 (0.3940–0.5040) | 0.0635 | **`TARGET_NOT_ACHIEVED`** |
| `60pct` | 0.60 | 0.4484 (0.3940–0.5040) | 0.0635 | **`TARGET_NOT_ACHIEVED`** |
| `70pct` | 0.70 | 0.4484 (0.3940–0.5040) | 0.0635 | **`TARGET_NOT_ACHIEVED`** |
| `80pct` | 0.80 | 0.4484 (0.3940–0.5040) | 0.0635 | **`TARGET_NOT_ACHIEVED`** |

### Safety Lock
All hard locks remain intact. Phase 35 not started automatically.

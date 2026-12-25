# Phase 25 Final Acceptance Report

**Engine Version:** `cf-trade-management-v25.0.0`
**Generated (UTC):** `2026-12-25T11:58:58.123558+00:00`
**Matched Entries Evaluated:** **`3,906`** (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT` H1, elapsed `2.21s`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 26:** Not started automatically.


## Phase 25 Final Scorecard
| Component | Status | Evidence |
| --- | --- | --- |
| Trade Management Engine | **`IMPLEMENTATION_COMPLETE`** | `trade_management_engine.py` (`cf-trade-management-v25.0.0`) |
| Non-Executing Evaluate API | **`IMPLEMENTATION_COMPLETE`** | `POST /api/v1/capital/position/evaluate` |
| Matched-Entry Experiment (`n=3,906`) | **`RESEARCH_VALIDATED` (No Promotion)** | `0/6` policies positive; `TIME_EXIT_24H` least negative (`-0.0541R`) |
| Win-Rate Milestones (`60/70/80%`) | **`TARGET_NOT_ACHIEVED`** | `PARTIAL_50_50_BE` `45.88%` WR but worse E[R] (`-0.1074R`) |
| Real-Account Verdict | **`NOT_READY_FOR_LIVE`** | `live_trading_enabled=false`, `real_trading_authorized=false` |
| Electron Desktop UI | **`ELECTRON_VERIFICATION_PENDING`** | Visual acceptance pending |

| Exit Policy | WR | 1.0x E[R] | 1.5x E[R] | 2.0x E[R] | PF | Max DD (R) | Avg Hold (h) | Avg Win (R) | Avg Loss (R) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BASELINE_FIXED_SL_TP | 31.85% | -0.0762 | -0.1442 | -0.2122 | 0.899 | 347.69 | 15.63 | 2.133 | -1.108 |
| ECONOMIC_BE_AT_1R | 20.46% | -0.0866 | -0.1522 | -0.2132 | 0.843 | 390.65 | 11.39 | 2.272 | -0.693 |
| ATR_TRAIL_AFTER_1R | 36.84% | -0.0795 | -0.1454 | -0.2114 | 0.867 | 368.19 | 11.42 | 1.409 | -0.948 |
| PARTIAL_50_50_BE | 45.88% | -0.1074 | -0.1797 | -0.2514 | 0.823 | 438.87 | 12.71 | 1.088 | -1.12 |
| GIVEBACK_30PCT_AFTER_1_5R | 41.07% | -0.0697 | -0.1358 | -0.2019 | 0.894 | 323.63 | 11.75 | 1.427 | -1.113 |
| TIME_EXIT_24H | 36.12% | -0.0541 | -0.1208 | -0.1875 | 0.92 | 301.21 | 12.64 | 1.714 | -1.054 |

Phase 26 has **not** been started automatically.

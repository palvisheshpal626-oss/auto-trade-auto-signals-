# Phase 29 Final Acceptance Report

**Engine Version:** `cf-strategy-tournament-v29.0.0`
**Tournament Run ID:** `trn-d1ba66cba7` | **Generated (UTC):** `2026-12-25T12:18:07.299840+00:00`
**Candidates Evaluated:** **`14`** | **Eligible Cost-Robust Challengers:** **`0`**
**Best Holding Horizon (Relative):** **`24h`** | **Elapsed:** **`14.01s`**
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **50/60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 30:** Not started automatically.


## Phase 29 Final Scorecard
| Component | Status | Evidence |
| --- | --- | --- |
| Strategy Tournament Engine | **`IMPLEMENTATION_COMPLETE`** | `strategy_tournament_engine.py` (`cf-strategy-tournament-v29.0.0`) |
| Read-Only Tournament API | **`IMPLEMENTATION_COMPLETE`** | `GET /api/v1/capital/strategies/tournament` |
| Holding-Period Grid (`12/24/48/72h`) | **`RESEARCH_VALIDATED`** | Best relative `24h` (`-0.0762R`); all 4 negative |
| Fair Tournament (`14` candidates) | **`0 / 14` ELIGIBLE** | `#1 CF_MEAN_REVERSION|SHORT`: `1x=+0.0120R`, `2x=-0.1267R` |
| Win-Rate Milestones (`50/60/70/80%`) | **`TARGET_NOT_ACHIEVED`** | `auto_promotion_applied=false` |
| Real-Account Verdict | **`NOT_READY_FOR_LIVE`** | `live_trading_enabled=false`, `real_trading_authorized=false` |
| Electron Desktop UI | **`ELECTRON_VERIFICATION_PENDING`** | Visual acceptance pending |

| Rank | Candidate | Trades | WR | 1.0x E[R] | 2.0x E[R] | PF | Max DD (R) | Score (Non-Prob) | Eligible |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CF_MEAN_REVERSION|SHORT | 79 | 40.51% | +0.0120 | -0.1267 | 1.019 | 14.38 | -0.07555 | False |
| 2 | CF_BREAKOUT_RETEST|SHORT | 894 | 36.35% | -0.0150 | -0.1411 | 0.977 | 58.841 | -0.08463 | False |
| 3 | CF_TREND_FOLLOWING|SHORT | 1609 | 36.54% | -0.0469 | -0.1713 | 0.928 | 107.407 | -0.11578 | False |
| 4 | CF_MOMENTUM|SHORT | 1688 | 36.85% | -0.0495 | -0.1825 | 0.926 | 117.727 | -0.12297 | False |
| 5 | CF_BREAKOUT_RETEST|LONG | 928 | 36.21% | -0.0470 | -0.1887 | 0.931 | 70.025 | -0.1254 | False |
| 6 | CF_PULLBACK_CONTINUATION|SHORT | 1552 | 34.47% | -0.0966 | -0.2327 | 0.859 | 167.048 | -0.17541 | False |
| 7 | CF_MOMENTUM|LONG | 1551 | 34.36% | -0.1025 | -0.2481 | 0.855 | 166.36 | -0.18603 | False |
| 8 | CF_VOL_EXPANSION|LONG | 293 | 34.13% | -0.1289 | -0.2502 | 0.817 | 53.528 | -0.20782 | False |
| 9 | CF_TREND_FOLLOWING|LONG | 1496 | 33.96% | -0.1312 | -0.2684 | 0.816 | 220.976 | -0.21457 | False |
| 10 | CF_RANGE_TRADING|SHORT | 571 | 34.5% | -0.1516 | -0.3029 | 0.786 | 102.344 | -0.24517 | False |
| 11 | CF_VOL_EXPANSION|SHORT | 306 | 31.7% | -0.1784 | -0.2892 | 0.747 | 62.119 | -0.2541 | False |
| 12 | CF_MEAN_REVERSION|LONG | 49 | 36.73% | -0.1628 | -0.2931 | 0.765 | 13.682 | -0.25587 | False |
| 13 | CF_PULLBACK_CONTINUATION|LONG | 1495 | 32.51% | -0.1675 | -0.3114 | 0.77 | 254.071 | -0.25644 | False |
| 14 | CF_RANGE_TRADING|LONG | 390 | 31.54% | -0.2295 | -0.3621 | 0.691 | 89.609 | -0.31878 | False |

Phase 30 has **not** been started automatically.

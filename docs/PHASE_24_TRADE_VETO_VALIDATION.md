# Phase 24 Trade Veto Validation

**Protection Version:** `cf-capital-protection-v24.0.0` | **Loss Engine:** `cf-loss-prediction-v24.0.0`
**Generated (UTC):** `2026-12-25T11:55:05.155353+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 25:** Not started automatically.


## Precision vs Coverage (`LIGHTGBM`, lowest predicted loss probability)
| Top % (Lowest Loss Prob) | Trades | Win Rate | Expectancy (R) |
| --- | --- | --- | --- |
| 1% | 14 | 35.71% | 0.0199 |
| 5% | 74 | 33.78% | -0.0188 |
| 10% | 149 | 35.57% | 0.0382 |
| 20% | 298 | 37.58% | 0.146 |
| 30% | 447 | 36.91% | 0.1186 |
| 100% | 1493 | 34.09% | 0.0089 |

`evaluate_trade_veto()` preserves analytical `direction` (`BUY`/`SELL`) separately from `qualification: REJECTED`.

# Phase 24 Regression Tests

**Protection Version:** `cf-capital-protection-v24.0.0` | **Loss Engine:** `cf-loss-prediction-v24.0.0`
**Generated (UTC):** `2026-12-25T11:55:05.155353+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 25:** Not started automatically.


## Regression Suites
- New deterministic suite: `backend/tests/test_phase24_capital_protection.py` (3 comprehensive test groups covering cash-flow-adjusted equity, 5-tier drawdown throttle, daily reset preserving weekly/kill-switch locks, consecutive loss streaks excluding breakeven/untriggered, market stress, liquidation buffer safety, trade veto keeping direction intact, classifier metrics, strategy suspension, and grounded MOTI summary).
- Full 49-suite `pytest` regression: **`194 passed, 0 failed, 250 warnings in 91.05s`** (exit code `0`).

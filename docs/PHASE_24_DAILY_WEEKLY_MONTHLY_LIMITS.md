# Phase 24 Daily Weekly Monthly Limits

**Protection Version:** `cf-capital-protection-v24.0.0` | **Loss Engine:** `cf-loss-prediction-v24.0.0`
**Generated (UTC):** `2026-12-25T11:55:05.155353+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 25:** Not started automatically.


## Period Isolation
- `reset_daily_locks_preserve_higher()` clears only `period_scope = 'DAILY'` locks; `WEEKLY`, `MONTHLY`, `DRAWDOWN`, and `EMERGENCY_STOP` locks persist untouched across daily rollovers and backend restarts.

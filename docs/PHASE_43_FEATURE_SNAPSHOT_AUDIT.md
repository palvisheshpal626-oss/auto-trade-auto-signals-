# Phase 43 — Feature Snapshot Audit

**Generated (UTC):** `2026-12-26T04:09:04.404759+00:00`

All `70` historical `TIME_EXIT_*` rows lack matching immutable rows in `p35_immutable_predictions` (`SNAPSHOT_UNAVAILABLE`). Zero post-hoc features were fabricated.

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`

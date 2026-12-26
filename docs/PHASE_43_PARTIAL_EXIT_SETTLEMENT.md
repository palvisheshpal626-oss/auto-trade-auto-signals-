# Phase 43 — Partial Exit Settlement

**Generated (UTC):** `2026-12-26T04:09:04.404759+00:00`

Implemented exact quantity-weighted `settle_partial_exit_trade()`. Synthetic Fixture F verified (`qty=2, 1@110 + 1@95, cost=1 -> gross=5, net=4`).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`

# Phase 25 Dynamic Exit Engine

**Engine Version:** `cf-trade-management-v25.0.0`
**Generated (UTC):** `2026-12-25T11:58:58.123558+00:00`
**Matched Entries Evaluated:** **`3,906`** (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT` H1, elapsed `2.21s`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 26:** Not started automatically.


## Implementation (`trade_management_engine.py`)
- Persistent 12-state position lifecycle (`cf_managed_positions`, `cf_position_events`).
- Separate sources: `SHADOW`, `MT5_DEMO`, `BINANCE_FUTURES_DEMO`, `READ_ONLY_REAL`, `MANUAL_UNVERIFIED_POSITION` (never auto-adopts external broker positions).
- Non-executing endpoint: `POST /api/v1/capital/position/evaluate`.

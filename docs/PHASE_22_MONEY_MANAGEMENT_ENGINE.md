# Phase 22 Money Management Engine

**Engine Version:** `cf-money-management-v22.0.0`
**Generated (UTC):** `2026-12-25T11:49:18.985040+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**Phase 23:** Not started automatically.


## Status: `IMPLEMENTATION_COMPLETE`
- Module: `backend/app/core/money_management_engine.py` (`cf-money-management-v22.0.0`).
- Features: `Decimal` precision exact linear sizing, `INSUFFICIENT_CAPITAL` protection, TP1/TP2/TP3 partial exit reconciliation, net R:R >= `1.80`, progressive drawdown throttle (`1.0 / 0.5 / 0.25 / 0.0`), non-executing `POST /api/v1/capital/size-preview`, and `/capital` calculator UI.

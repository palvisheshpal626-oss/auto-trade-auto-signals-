# Phase 36 Manual Trade Journal

**Engine Version:** `cf-trading-journal-v36.0.0`
**Generated (UTC):** `2026-12-25T13:24:47.836685+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Binance Authenticated History:** **`AUTHENTICATION_REQUIRED`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 37:** Not started automatically.


Manual real-account profiles (`MANUAL_UNVERIFIED`) and trade recording (`OPEN`, partial/full exit, append-only corrections) work without real-account API keys via `trading_journal_engine.py` and `POST /api/v1/capital/journal/accounts` + `/trades`.

# Phase 36 Partial Exit Accounting

**Engine Version:** `cf-trading-journal-v36.0.0`
**Generated (UTC):** `2026-12-25T13:24:47.836685+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Binance Authenticated History:** **`AUTHENTICATION_REQUIRED`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 37:** Not started automatically.


Weighted average exit pricing, remaining-quantity tracking, fee allocation, and strict over-closure rejection (`exit_qty > remaining_qty` raises `ValueError`). Verified in `test_phase36_trading_journal.py`.

# Phase 37 Assistant Architecture

**Engine Version:** `cf-moti-assistant-v37.0.0`
**Generated (UTC):** `2026-12-25T13:30:28.685647+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Physical Wake-Word:** **`PENDING_OPERATOR_TEST`** | **Physical Speaker:** **`PENDING_OPERATOR_CONFIRMATION`**
**Final Verdict:** **`TECHNICAL_PASS_PHYSICAL_PENDING`** | **Phase 38:** Not started automatically.


Added `backend/app/core/moti_assistant_core.py` (`cf-moti-assistant-v37.0.0`) with exact-once greeting, intent router, typed tool registry, numerical/symbol extraction, prompt-injection & execution safety blocker, and durable SQLite persistence (`p37_moti_preferences`, `p37_moti_conversations`).

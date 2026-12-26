# Prospective Worker Root Cause & Repair

**Generated UTC:** `2026-12-26T06:27:48.097419+00:00`  
**Worker PID:** `15056` (`shadow_live_worker_v1`)  
**Latest Heartbeat:** `[3, 'shadow_live_worker_v1', 15056, 3, 'ALIVE_READ_ONLY', '2026-12-26T06:27:53.241475+00:00']`  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Manual Signal Status:** **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`**

## Root Cause
`p35_immutable_predictions` previously held only `5` rows (all `WAIT`, from campaign `p53-exploratory-shadow-v1`) because unvalidated manual signals correctly fail closed and no separate persistent exploratory SHADOW worker table existed to record raw pre-outcome model/rule predictions independently of manual certification.

## Repair Implemented
- Created persistent idempotent SQLite tables in `trading_system.db` via `backend/app/core/live_shadow_campaigns.py`:
  - `shadow_challenger_campaigns`: **`6`** registered (`C01`–`C06`)
  - `shadow_virtual_accounts`: **`7`** initialized (`10–1,000 USDT`)
  - `shadow_worker_heartbeats`: **`3`** persisted (latest: `[3, 'shadow_live_worker_v1', 15056, 3, 'ALIVE_READ_ONLY', '2026-12-26T06:27:53.241475+00:00']`)
  - `shadow_live_predictions`: **`6`** genuine pre-outcome predictions persisted (`outcome_status='PENDING_MATURITY'`, `final_manual_signal='WAIT'`)
- Existing `p35_immutable_predictions` (`5` rows) preserved untouched.
- Restart recovery verified via brand-new read-only SQLite connection.

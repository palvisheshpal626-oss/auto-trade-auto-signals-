# Controlled Two-Process OS Worker Restart Verification

**Generated UTC:** `2026-12-26T06:34:04.514598+00:00`  
**Baseline Commit:** `032c62b` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`**

```json
{
  "before_state": {
    "campaigns": 6,
    "accounts": 7,
    "predictions": 6,
    "heartbeats": 3
  },
  "after_state": {
    "campaigns": 6,
    "accounts": 7,
    "predictions": 6,
    "heartbeats": 5
  },
  "proc1_pid": 15428,
  "proc1_heartbeat_id": 4,
  "proc2_pid": 5760,
  "proc2_heartbeat_id": 5,
  "distinct_os_pids": true,
  "zero_duplicate_campaigns": true,
  "zero_duplicate_predictions": true,
  "zero_lost_accounts": true,
  "heartbeats_incremented_by_2": true
}
```

- **Distinct OS PIDs Verified:** `proc1_pid = 15428` (heartbeat `#4`) → `proc2_pid = 5760` (heartbeat `#5`).
- **Data Preservation:** `zero_duplicate_campaigns=True`, `zero_duplicate_predictions=True`, `zero_lost_accounts=True`, `heartbeats_incremented_by_2=True`.

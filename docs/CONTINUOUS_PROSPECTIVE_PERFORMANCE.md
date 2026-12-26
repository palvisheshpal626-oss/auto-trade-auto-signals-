# Continuous Prospective Performance & Live Dashboard API

**Generated UTC:** `2026-12-26T06:34:04.514598+00:00`  
**Baseline Commit:** `032c62b` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`**

Read-only database-backed endpoints mounted at `/api/v1/shadow-live/*`:

```json
{
  "/api/v1/shadow-live/status": 200,
  "/api/v1/shadow-live/campaigns": 6,
  "/api/v1/shadow-live/accounts": 7,
  "/api/v1/shadow-live/predictions": 6
}
```

Campaigns `C01`–`C06` remain `ACTIVE_EXPLORATORY_SHADOW` with `6` immutable pre-outcome predictions (`PENDING_MATURITY`). Elapsed live observation is honestly `< 15 min` (zero fabricated elapsed time).

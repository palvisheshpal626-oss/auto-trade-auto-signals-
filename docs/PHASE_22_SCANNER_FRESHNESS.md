# Phase 22 Scanner Freshness

**Engine Version:** `cf-money-management-v22.0.0`
**Generated (UTC):** `2026-12-25T11:49:18.985040+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**Phase 23:** Not started automatically.


## Status: `FAILED` (Below 95% Target)
- Live SQLite: `cf_universe_screen=517`, `cf_symbol_analyses=439`, **`fresh_6h=16`** (`3.64%` fresh within 6 hours vs `95%` target).
- Root cause: bounded 10-symbol/cycle rotation (`~3.5 min/cycle`) takes ~`2.5h` for `439` symbols only if uninterrupted; daemon restarts & rate limits leave most symbols stale.

# Phase 41 — Scanner Freshness Audit

**Generated (UTC):** `2026-12-26T02:40:33.507212+00:00`  
**Table:** `cf_symbol_analyses` (timestamp column: `analyzed_at_utc`)  
**Total Tracked Symbols:** `461`  
**Fresh Within 6h:** **`160 / 461` (`34.7%`)** (target: `>= 95%`)  
**Oldest Timestamp (UTC):** `2026-12-23T06:55:29.655646+00:00`  
**Newest Timestamp (UTC):** `2026-12-25T13:57:15.598946+00:00`

**Assessment:** Scanner freshness remains a genuine infrastructure gap (`LONG_DURATION_TEST_INCOMPLETE` stays open). Because the supervisor backend was stopped on server restart, re-running a monitored continuous scan cycle and soak test is scheduled after disk headroom recovery.

## Safety Lock Verification
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`

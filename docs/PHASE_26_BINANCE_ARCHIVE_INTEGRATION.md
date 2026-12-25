# Phase 26 Binance Archive Integration

**Engine Version:** `cf-historical-replay-v26.0.0`
**Generated (UTC):** `2026-12-25T12:03:08.197335+00:00`
**DuckDB Candles:** **`430,423`** | **Duplicates:** **`0`** | **Invalid OHLC/Vol:** **`0`**
**Disk E: Free:** **`4.53 GB`** (quota guard `min_free_gb=2.0`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 27:** Not started automatically.


## `https://data.binance.vision/` Reachability
- HEAD probe: **`reachable=True` (`status=200`)**
- Bulk multi-GB tick downloads are intentionally **quota-guarded** because `E:` currently has only **`4.53 GB` free**.
- Archive path-traversal protection (`is_safe_archive_member()`) implemented and unit-tested.

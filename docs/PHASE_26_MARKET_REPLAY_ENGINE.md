# Phase 26 Market Replay Engine

**Engine Version:** `cf-historical-replay-v26.0.0`
**Generated (UTC):** `2026-12-25T12:03:08.197335+00:00`
**DuckDB Candles:** **`430,423`** | **Duplicates:** **`0`** | **Invalid OHLC/Vol:** **`0`**
**Disk E: Free:** **`4.53 GB`** (quota guard `min_free_gb=2.0`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 27:** Not started automatically.


## Deterministic Virtual Replay Clock
- `MarketReplayClock` (`backend/app/core/historical_replay_engine.py`): `events_replayed=200`, `progress=100.0%`, `isolated_from_live=True`.
- Zero replay orders can reach MT5 or Binance execution adapters.

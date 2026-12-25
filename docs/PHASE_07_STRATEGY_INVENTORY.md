# Phase 07 — Strategy Inventory
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-adaptive-selector-v7.0.0` | **Generated:** `2026-12-25T04:29:20.174822+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE` | **80% Target:** `TARGET_NOT_ACHIEVED`


- Registered & implemented in `STRATEGY_REGISTRY` (`backend/app/crypto_futures/strategies.py`): **10** distinct strategies (`v1.0.0`), all paired with `v2.0.0` research parameter sets (`STRATEGY_V2_RESEARCH_PARAMS`, enforcing `tp1_r >= 1.85`).
- OHLCV-standalone (`7`): `CF_TREND_FOLLOWING`, `CF_MOMENTUM`, `CF_BREAKOUT_RETEST`, `CF_MEAN_REVERSION`, `CF_VOL_EXPANSION`, `CF_PULLBACK_CONTINUATION`, `CF_RANGE_TRADING`.
- Feed-dependent (`3`): `CF_FUNDING_BASIS_MEAN_REV`, `CF_ORDERFLOW_CONFIRMATION`, `CF_MTF_CONFLUENCE` (honestly return `INSUFFICIENT_DATA` when live feeds absent; `24,864` bar evaluations each in DuckDB OHLCV benchmark).

# Phase 07 — Feature Dependency Graph
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-adaptive-selector-v7.0.0` | **Generated:** `2026-12-25T04:29:20.174822+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE` | **80% Target:** `TARGET_NOT_ACHIEVED`


- Every strategy exposes `required_features` and `optional_features` via `build_unified_strategy_registry`.
- Mandatory missing feeds never get fabricated: feed-dependent strategies return `INSUFFICIENT_DATA` (`3/10` in OHLCV-only scans).

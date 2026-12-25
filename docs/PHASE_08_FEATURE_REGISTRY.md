# Phase 08 — Feature Registry
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- `build_feature_registry()` defines **`16`** dimensionless, strictly causal features (`cf-features-v8.0.0`): price action (`6`), trend/momentum (`5`), volatility/regime/flow (`5`).
- Verified unique IDs and `CAUSAL_CLOSED_BAR_ONLY` status in `test_phase08_feature_registry_and_causality`.

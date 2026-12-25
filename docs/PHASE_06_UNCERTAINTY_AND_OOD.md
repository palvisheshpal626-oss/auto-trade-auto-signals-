# Phase 06 — Uncertainty & Out-of-Distribution (OOD)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


Explicit `uncertain_reasons` taxonomy separates data failures from market ambiguity:
- `MISSING_DATA`
- `STALE_DATA`
- `INSUFFICIENT_HISTORY`
- `LOW_POSTERIOR_CONFIDENCE` (triggered live on `SOLUSDT` H1 with `hmm_max_p = 0.5308 < 0.55`!)
- `CONFLICTING_FEATURES`
- `OUT_OF_DISTRIBUTION` (causal z-score `>= 4.0` vs past 120 bars)
- `GENUINE_MARKET_UNCERTAINTY`

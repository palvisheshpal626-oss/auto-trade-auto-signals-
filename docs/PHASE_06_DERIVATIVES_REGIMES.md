# Phase 06 — Derivatives Regimes
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


- Classifies `funding_rate` (`>=+5 bps` -> `CROWDED_LONG_FUNDING`, `<=-5 bps` -> `CROWDED_SHORT_FUNDING`) and `basis_bps` (`|basis|>=25 bps` -> `ELEVATED_BASIS`).
- All 5 live majors returned `NEUTRAL_FUNDING` during the `2026-12-25` scan.

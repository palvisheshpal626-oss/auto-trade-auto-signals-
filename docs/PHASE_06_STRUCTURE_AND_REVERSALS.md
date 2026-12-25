# Phase 06 — Structure & Transition Reversals
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


- Reuses `causal_pattern_engine._atr_array` and Phase 03/04 structural conventions.
- Distinguishes `IMPULSIVE_BULLISH` / `IMPULSIVE_BEARISH` (`ER20 >= 0.45` and `ADX14 >= 25`) from `CHOPPY_WHIPSAW`, `RANGE_BOUND`, and `TRANSITION_REVERSAL`.
- In DuckDB breakout forensics, `TRANSITION_REVERSAL_WATCH` (`n=30`) produced `-0.0720R` (`PF 0.892`).

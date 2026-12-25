# Phase 06 — Macro & Event Context
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


- Macro/news shock feeds are not fused into `classify_market_regime` in Phase 06.
- Extreme macro/event price moves are caught reactively via causal `OUT_OF_DISTRIBUTION_STRESS` (`max(|ret_z|, |atr_z|, |vol_z|) >= 4.0`) and `EXTREME_VOLATILITY_EXPANSION` (`vol_percentile_causal >= 96%` or `atr_pct >= 4.0%`).

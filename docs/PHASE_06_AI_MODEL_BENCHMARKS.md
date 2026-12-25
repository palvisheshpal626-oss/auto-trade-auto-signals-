# Phase 06 — AI Model Benchmarks
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


- No supervised regime-to-outcome probability model was promoted in Phase 06.
- All regime scores and HMM posteriors carry `is_win_probability = false` — a high HMM state posterior measures latent feature-state membership, NOT trade win probability.
- Phase 06 benchmark baseline uses deterministic causal rules + forward-filtered HMM + GARCH(1,1) + ADWIN.

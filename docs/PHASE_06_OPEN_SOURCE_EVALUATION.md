# Phase 06 — Open-Source Evaluation
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


| Library | Version (`.venv`) | Role in Phase 06 | Status |
|---|---|---|---|
| `hmmlearn` | `0.3.3` | Causal Gaussian HMM with custom pure forward filter | `INTEGRATED` |
| `arch` | `9.0.0` | Optional GARCH(1,1) 1-step volatility forecast with safe fallback | `INTEGRATED` |
| `river` | `0.27.0` | Online `ADWIN(delta=0.002)` volatility/magnitude drift detection | `INTEGRATED` |
| `scikit-learn` | `1.10.0` | Available for clustering/benchmarks | `AVAILABLE` |
| `statsmodels` | `0.15.0` | Available for time-series diagnostics | `AVAILABLE` |
| `ruptures` | `1.1.10` (`research_envs/fincept`) | Offline change-point research via Python 3.11 bridge | `RESEARCH_ENV_ONLY` |

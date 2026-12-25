# Phase 06 — Volatility Regimes, EWMA & GARCH(1,1)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


- Causal `ATR14%` rolling percentile rank against strictly past window (`<=200` bars).
- Causal `EWMA` volatility (`lambda = 0.94`).
- Optional `arch` `GARCH(1,1)` zero-mean normal model (fit on up to 400 past log returns, graceful `MODEL_UNAVAILABLE` fallback).
- Live BTCUSDT H1 verification sample: status `OK`, model `GARCH(1,1)`, forecast_vol_pct `0.3869%`, alpha `0.0965`, beta `0.9017`.

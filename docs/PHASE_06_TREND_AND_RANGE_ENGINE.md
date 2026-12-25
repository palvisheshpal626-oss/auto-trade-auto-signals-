# Phase 06 — Trend, Range & Choppy Engine
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


Metrics computed strictly causally at the latest closed bar:
- Kaufman Efficiency Ratio (`ER20`)
- Choppiness Index (`CHOP14`, `>61.8` choppy/ranging)
- Wilder `ADX14`, `+DI14`, `-DI14`
- `EMA21` / `EMA50` separation % and 5-bar slope % (reusing `mtf_intelligence._ema`)
- `ema_flip_rate_20`: frequency of close crossing `EMA21` over the last 20 bars (`>=0.30` with `CHOP14 >= 60` classifies `CHOPPY_WHIPSAW`).

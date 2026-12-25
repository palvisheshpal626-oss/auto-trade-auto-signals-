# Phase 06 — Regime Transitions & Hysteresis
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


- `apply_transition_hysteresis(raw_labels, min_confirm_bars=3)` requires 3 consecutive bars of a candidate regime before flipping the confirmed active label.
- Verified on `150` sampled BTCUSDT H1 bars:
  - Raw flips: **`53`**
  - Confirmed flips: **`15`** (`71.7%` flicker reduction).

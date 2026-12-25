# Phase 06 — Clustering Models Assessment
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


- `scikit-learn 1.10.0` is available for offline unsupervised regime discovery.
- Unsupervised full-sample clustering (e.g., K-Means across an entire history) is **excluded** from live decision-time inference because full-sample centroids leak future distributions and suffer label-switching instability.

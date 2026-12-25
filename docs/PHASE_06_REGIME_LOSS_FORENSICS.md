# Phase 06 — Regime Loss Forensics
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


- Largest cumulative loss buckets for naive 20-bar breakouts at `1x` cost:
  1. `TREND_UP`: `n=445`, `-70.57R` (`-0.1586R`/trade)
  2. `TREND_DOWN`: `n=417`, `-53.98R` (`-0.1294R`/trade)
  3. `STRONG_TREND_DOWN`: `n=382`, `-51.87R` (`-0.1358R`/trade)
  4. `VOLATILITY_COMPRESSION`: `n=352`, `-50.12R` (`-0.1424R`/trade)
  5. `STRONG_TREND_UP`: `n=447`, `-45.90R` (`-0.1027R`/trade)
- Interpretation: Entering raw 20-bar breakouts *after* a trend is already extended frequently buys/sells local exhaustion, paying spread/slippage into mean-reversion pullbacks.

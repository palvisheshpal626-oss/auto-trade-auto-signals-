# Phase 06 — Liquidity & Order Flow Integration
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


- Accepts live `spread_bps` (`>8.0 bps` -> `THIN_OR_WIDE`, else `DEEP_NORMAL`, missing -> `UNAVAILABLE`).
- Accepts live `taker_buy_ratio` from Phase 05 (`>=0.56` -> `BUYER_DOMINATED`, `<=0.44` -> `SELLER_DOMINATED`), falling back to relative bar volume (`>=1.5` high, `<=0.6` low).

# Phase 08 — Triple-Barrier Validation & Intrabar Ambiguity
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- Conservative rule verified by `test_phase08_triple_barrier_conservative_intrabar_ambiguity`: when SL and TP are both touched inside one candle, outcome resolves to `STOP_LOSS_AMBIGUOUS_INTRABAR` (`LOSS`).
- Observed intrabar ambiguity rate in DuckDB benchmark: LONG `0.09%`, SHORT `0.03%`, POOLED `0.06%`.

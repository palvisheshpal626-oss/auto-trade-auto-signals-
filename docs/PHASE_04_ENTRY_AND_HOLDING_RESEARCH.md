# PHASE 04 — ENTRY AND HOLDING RESEARCH

- Reuses repaired `simulate_slice_fast()` honoring `params["max_hold_bars"]` (`M15 12h: -0.2407R`, `H1 24h: -0.0830R`, `H4 48h: -0.0229R`).
- Timeframe-aware adaptive TTL (`compute_adaptive_ttl_hours()`) remains active in `signal_store.py`.

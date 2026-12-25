# PHASE 04 — PATTERN SMC INTEGRATION

- `analyze_single_timeframe_snapshot()` directly calls Phase 02 `detect_causal_patterns(use_talib=False)` and Phase 03 `analyze_smc()` on synchronized closed candles.
- Exposes per-timeframe `patterns` (`consensus`, `confirmed_count`, `structure_tag`) and `smc` (`bias`, `dealing_range_zone`, `active_fvgs`, `active_obs`, `mss`).

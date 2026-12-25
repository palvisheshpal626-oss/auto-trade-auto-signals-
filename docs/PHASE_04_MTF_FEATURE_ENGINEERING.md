# PHASE 04 — MTF FEATURE ENGINEERING

- Versioned schema `cf-causal-mtf-v4.0.0` exposes per-timeframe `trend_state`, `trend_score`, `ema_sep_pct`, `ema_slope_pct`, `atr_pct`, `regime`, `patterns`, and `smc` alongside `weighted_trend_score`, `long_alignment_score`, `short_alignment_score`, `conflict_score`, and `data_completeness_score`.
- Strictly `is_win_probability = False` and `execution_allowed = False`.

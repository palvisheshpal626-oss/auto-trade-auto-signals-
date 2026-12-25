# PHASE 02 — PATTERN FEATURE ENGINEERING

- Exposed structured causal features per detection in `CausalPatternRecord`: `pattern_family`, `pattern_name`, `direction`, `formation_start_ts`, `formation_end_ts`, `detection_ts`, `confirmation_ts`, `key_levels`, `lifecycle_state`, `quality_score`, `quality_components`, `event_cluster_id`, `detector_version`.
- `is_win_probability = False` enforced on every record.
- Prefix-invariance verified on real DuckDB `BTCUSDT` H1 (`t=220`, `+60` future bars appended → `prefix_invariant_pass = true`).

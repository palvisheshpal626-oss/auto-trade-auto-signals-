# PHASE 03 — SMC FEATURE ENGINEERING

- Every `analyze_smc()` result exports deterministic, versioned (`cf-causal-smc-v3.0.0`), strictly causal features (`structure`, `liquidity_map`, `sweeps`, `mss`, `displacement`, `fvgs`, `order_blocks`, `dealing_range`, `event_cluster_id`).
- `is_win_probability = False` and `execution_allowed = False` enforced on every payload.

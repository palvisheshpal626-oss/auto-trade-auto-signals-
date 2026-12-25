# Phase 20.2.1 — Advanced Causal Feature Engineering
Expanded from `10` to **`16`** strictly causal features:
added `range_pos_20`, `wick_rejection_ratio`, `ts_mom_12_pct`, `ts_mom_24_pct`, `body_to_range`, `is_h4`.
Impact: `MODEL_D_LIGHTGBM` expectancy jumped **`+0.0685R` (10F) → `+0.1961R` (16F)** (`+0.1276R` lift!); `MODEL_C_HIST_GB` AUC rose **`0.5122 → 0.5238`**.

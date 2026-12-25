# Phase 20.2.2 — Optuna LightGBM & HistGB Research (`p2022-20261223152646`)
**Dataset:** `13,111` causal H1/H4 samples (`60%` train | `20%` val | `20%` untouched holdout, `12-bar` embargo). **Baseline Holdout:** WR `31.71%` | Exp `-0.0404R`.

| Model | Val LogLoss | AUC | PR-AUC | Raw BSS | Platt Cal BSS | Top-10% WR / Exp (`n=261`) |
|---|---:|---:|---:|---:|---:|---|
| **`OPTUNA_HIST_GB_16F`** | **`0.5991`** | **`0.5280`** | **`0.3360`** | **`-0.0008`** | `-0.0054` | **`38.31%` / `+0.1361R`** |
| **`OPTUNA_LIGHTGBM_16F`** | `0.6007` | `0.5196` | `0.3301` | `-0.0019` | `-0.0055` | `33.72%` / `+0.0046R` |

- `OPTUNA_HIST_GB_16F` best params: `max_iter=60, max_depth=3, lr=0.0107, min_samples_leaf=150, l2=2.17`.
- `OPTUNA_LIGHTGBM_16F` best params: `n_estimators=120, max_depth=5, num_leaves=5, lr=0.0150, min_child=45, reg_lambda=2.65`.
- Top LightGBM features: `ema_spread_pct (85)`, `range_pos_20 (82)`, `atr_pct (58)`, `risk_bps (50)`, `atr_ratio (41)`.
- Neither model passed `BSS > 0` → `auto_promotion_applied = false`.

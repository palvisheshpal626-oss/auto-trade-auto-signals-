# MASTER STRATEGY IMPROVEMENT REPORT

**Generated:** 2026-12-23 UTC  
**Safety Lock:** `auto_promotion_applied = false` | `min_reward_risk = 1.80` (unchanged)

## 1. CatBoost `16F` vs LightGBM / HistGB / XGBoost (Apples-to-Apples `13,111` Trades)

Exact same chronological `60/20/20` split (`12`-bar embargo, `PREVIOUSLY_INSPECTED` holdout, `15.0 bps` cost):

| Model | Side | Holdout `n` | AUC / MAE | Spearman(`pred`, `net_r`) | Top-5% Exp R | Top-10% Exp R (PF) | Top-20% Exp R (PF) |
|---|---|---:|---:|---:|---:|---:|---:|
| **`CATBOOST_CLF_16F`** | `LONG` | 1,284 | **AUC `0.5446`** | `-0.0502` | — | `+0.0674R` (`1.092`) | `+0.0895R` (`1.123`) |
| `LGB_16F_BASELINE` | `LONG` | 1,284 | AUC `0.5286` | `-0.0254` | — | `+0.1054R` | `-0.1237R` |
| **`CATBOOST_ER_16F`** | `LONG` | 1,284 | MAE `1.3998` | **`+0.0619 (p=0.027)`** | **`+0.2167R` (`1.314`)** | **`+0.1633R` (`1.229`)** | `-0.0338R` (`0.956`) |
| `HISTGB_ER_16F` | `LONG` | 1,284 | MAE `1.4093` | `+0.0266` | `+0.2345R` | **`+0.3146R`** | `+0.0908R` |
| `LGB_ER_16F` | `LONG` | 1,284 | MAE `1.4095` | `+0.0444` | `+0.2446R` | `+0.1559R` | `+0.0073R` |
| **`CATBOOST_CLF_16F`** | `SHORT` | 1,339 | **AUC `0.5196`** | `-0.0237` | — | `+0.1780R` (`1.255`) | `+0.1304R` (`1.185`) |
| `LGB_16F_BASELINE` | `SHORT` | 1,339 | AUC `0.5085` | `-0.0366` | — | `+0.1685R` | `+0.1517R` |
| `CATBOOST_ER_16F` | `SHORT` | 1,339 | MAE `1.4881` | `+0.0207` | `+0.0321R` | `+0.1022R` (`1.143`) | `+0.1259R` (`1.185`) |
| **`LGB_ER_16F`** | `SHORT` | 1,339 | MAE `1.4866` | **`+0.0541 (p=0.048)`** | **`+0.2397R` (`1.340`)** | **`+0.2570R` (`1.400`)** | **`+0.2389R` (`1.372`)** |
| `HISTGB_ER_16F` | `SHORT` | 1,339 | MAE `1.4941` | `+0.0288` | `+0.0244R` | `+0.1281R` (`1.182`) | `+0.2280R` (`1.344`) |

## 2. Live Strategy Attribution & Repairs

- **Directional regime-alignment guard** live in [engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/engine.py) for `CF_TREND_FOLLOWING`, `CF_MOMENTUM`, and `CF_PULLBACK_CONTINUATION` (prevents counter-trend `LONG` in `DOWNTREND` and counter-trend `SHORT` in `UPTREND`).
- **`CF_MOMENTUM` ablation (`n=3,918`):** Trend-aligned (`-0.0549R`, `PF 0.926`, `maxDD 155.41R`) beat counter-trend (`-0.0791R`, `PF 0.893`), but **remains negative** — NOT declared economically repaired.
- **Root blocker for `Qualified opportunities = 0`:** `57 / 58` (`98.3%`) of active directional signals have `TP1 R:R` in `1.30–1.60`, below `min_reward_risk = 1.80`. Gate was NOT lowered.
- **Best live `M15` candidate:** `CF_ORDERFLOW_CONFIRMATION` (`n=18`, `50.00%` WR, `+0.2740R`, `PF 1.878`, `DD 2.6241R` — below sample floors).

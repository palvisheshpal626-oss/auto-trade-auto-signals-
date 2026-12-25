# MASTER LONG vs SHORT MODEL REPORT

**Run ID:** `mres-20261223160312`  
**Generated (UTC):** `2026-12-23T16:03:28.726996+00:00`  
**Script:** [master_research.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/master_research.py)  
**Dataset:** `13,111` trades via `simulate_slice_fast()` on unlocked DuckDB backup (`BTC/ETH/SOL/BNB/XRP`, `H1` + `H4`, 4 core strategies)  
**Split:** `PREVIOUSLY_INSPECTED_CHRONOLOGICAL_60_20_20_EMBARGO_12`  
**Cost Model:** `15.0 bps` taker + slippage  
**Raw JSON:** [master_long_short_results.json](file:///E:/AI%20tool%20for%20tr/scratch/master_long_short_results.json)

## 1. Feature Experiment (`16F` Baseline vs `28F` Microstructure/Rejection)

Added 12 causal microstructure/rejection features (`upper_wick_ratio`, `lower_wick_ratio`, `failed_bull_breakout`, `dist_20h_atr`, `dist_50h_atr`, `bear_mom_accel`, `rsi_overbought_fade`, `ema50_slope`, `consecutive_red_bars`, `vol_on_red_ratio`, `close_location_value`, `ret_skew_20`) to test whether they repair `SHORT` model quality.

| Model | Holdout `n` | ROC-AUC | Raw Brier | Raw BSS | Platt BSS | Spearman(`p`, `net_r`) | Top-10% WR | Top-10% Exp R | Top-10% Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `SHORT_LGB_16F_BASELINE` | 1,339 | **0.5085** | 0.23634 | -0.02769 | -0.02528 | -0.0366 (`p=0.181`) | 36.84% | **`+0.1685R`** | 15.5636R |
| `SHORT_LGB_28F_ENHANCED` | 1,339 | 0.5057 | 0.23723 | -0.03155 | -0.02894 | -0.0597 (`p=0.029`) | **41.35%** | `+0.1594R` | **10.7933R** |
| `SHORT_HISTGB_28F_ENHANCED` | 1,339 | 0.5082 | 0.23641 | -0.02800 | -0.03258 | -0.0558 (`p=0.041`) | 39.85% | `+0.1370R` | 16.8317R |
| `SHORT_LOGREG_28F_L2` | 1,339 | 0.4854 | 0.23644 | -0.02811 | **-0.02082** | **`-0.1485 (p=0.0)`** | 37.59% | `+0.1449R` | 18.2747R |
| `LONG_LGB_16F_BASELINE` | 1,284 | **0.5286** | 0.20717 | -0.02855 | **-0.00111** | -0.0254 (`p=0.364`) | **36.72%** | **`+0.1054R`** | **13.8888R** |
| `LONG_LGB_28F_ENHANCED` | 1,284 | 0.5163 | 0.20587 | -0.02209 | -0.00203 | -0.0846 (`p=0.002`) | 33.59% | `+0.0033R` | 18.6483R |
| `LONG_HISTGB_28F_ENHANCED` | 1,284 | 0.5016 | 0.20820 | -0.03364 | -0.00142 | -0.0939 (`p=0.001`) | 30.47% | `-0.0931R` | 22.7475R |
| `LONG_LOGREG_28F_L2` | 1,284 | 0.5095 | 0.20538 | -0.01967 | -0.00991 | **`-0.1719 (p=0.0)`** | 33.59% | `+0.0289R` | 19.1947R |

## 2. Honest Scientific Verdict — `TARGET_NOT_ACHIEVED`

1. **Adding 12 noisy candle/skew features (`28F`) did NOT improve generalization over `16F`.** It lowered `LONG` AUC (`0.5286 → 0.5163`) and `SHORT` AUC (`0.5085 → 0.5057`), and kept `BSS` negative on both sides.
2. **Root Objective Mismatch Discovered:** Both `LOGREG_28F_L2` models produced **statistically significant *negative* Spearman correlation with `net_r`** (`SHORT: -0.1485`, `LONG: -0.1719`, `p < 0.0001`). Binary classification (`y = 1 if net_r > 0`) learns to prefer high-probability/low-payoff setups rather than positive-expectancy R-multiples.
3. **Positive Selective Signal:** Even with weak global AUC, `SHORT_LGB_28F_ENHANCED` achieved `41.35%` Top-10% WR (`+0.1594R`, DD `10.7933R` vs `15.5636R` baseline), and `LONG_LGB_16F_BASELINE` achieved `+0.1054R` Top-10% (`36.72%` WR).
4. **Next High-Leverage Upgrade:** Replace binary win/loss classification with direct `E[net_r]` regression / cost-weighted ranking, and add genuine historical derivatives features (`funding`, `OI`, `basis`, `orderbook`) once deep history accumulates.

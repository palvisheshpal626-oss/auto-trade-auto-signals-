# Phase 20.2.1 — Portfolio & Tail-Risk Analytics (`999` Aligned H1 Bars)
Assets: `BNBUSDT, BTCUSDT, ETHUSDT, SOLUSDT, XRPUSDT` (equal-weight basket).
- `avg_pairwise_corr = 0.3449` | `max_pairwise_corr = 0.8988`
- `VaR 95% = -0.853%` | **`CVaR 95% = -1.409%`** | `VaR 99% = -1.632%` | **`CVaR 99% = -2.445%`**
- `excess_kurtosis = 5.512` (heavy tails confirmed; justifies conservative sizing & M18 limits).

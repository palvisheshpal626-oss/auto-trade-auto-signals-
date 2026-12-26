# Master Library Functional Execution Tests

**Generated UTC:** `2026-12-26T05:46:24.730263+00:00`  
**Python Runtime:** `3.13.17`  
**Disk Free:** `C: 105.51 GB` | `E: 37.67 GB`  
**SQLite:** `PRAGMA quick_check = ok`, `size=177.55 MB`, `sha256_16=7376ff90899b0747`  
**DuckDB:** `cf_candles=612,796` across `460` symbols, `size=92.26 MB`, `sha256_16=f9c9c19ef632e6d5`  
**Pytest Regression (37 suites, Phases 21–60):** **`192 passed in 4.57s`**  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`, `execution_allowed=False`

**Functional Passed:** `27` | **Missing:** `4` | **Failed:** `0`  
**`pip check` Conflict:** `ccxt 4.5.99 pins charset_normalizer==3.4.7 vs htmldate 1.11.0 (>=3.5.2) and trafilatura 2.4.0 (>=3.5.3)`

| Library | Version | Status | Time ms | Measured Output |
| --- | --- | --- | ---: | --- |
| NumPy | `2.5.5` | `FUNCTIONALLY_TESTED` | 13.54 | `eigval_max=246.90` |
| Pandas | `3.1.2` | `FUNCTIONALLY_TESTED` | 0.48 | `rolling_mean=0.0363` |
| Polars | `2.2.0` | `FUNCTIONALLY_TESTED` | 264.37 | `rows=90` |
| PyArrow | `26.0.1` | `FUNCTIONALLY_TESTED` | 7.72 | `num_rows=200` |
| DuckDB | `2.0.1` | `FUNCTIONALLY_TESTED` | 43.76 | `cf_candles=612796` |
| SciPy | `1.18.1` | `FUNCTIONALLY_TESTED` | 1095.79 | `spearman_r=0.8790` |
| Scikit-learn | `1.10.0` | `FUNCTIONALLY_TESTED` | 520.1 | `acc=1.00` |
| LightGBM | `4.7.0` | `FUNCTIONALLY_TESTED` | 33.06 | `p0=0.744` |
| XGBoost | `3.4.1` | `FUNCTIONALLY_TESTED` | 1990.79 | `p0=0.952` |
| River | `0.27.0` | `FUNCTIONALLY_TESTED` | 142.33 | `p=0.502` |
| Optuna | `5.1.0` | `FUNCTIONALLY_TESTED` | 379.88 | `best=0.0017` |
| MLflow | `3.18.1` | `FUNCTIONALLY_TESTED` | 1794.29 | `version=3.18.1, tracking_api=ok` |
| Statsmodels | `0.15.0` | `FUNCTIONALLY_TESTED` | 1607.93 | `r2=0.8039` |
| ARCH | `9.0.0` | `FUNCTIONALLY_TESTED` | 812.99 | `next_vol=1.2357` |
| hmmlearn | `0.3.3` | `FUNCTIONALLY_TESTED` | 186.22 | `states=2` |
| Ruptures | `1.1.10` | `FUNCTIONALLY_TESTED` | 51.76 | `bkps=1` |
| PyTorch | `2.15.0+cpu` | `FUNCTIONALLY_TESTED` | 3175.21 | `sum=10.0, cuda=False` |
| CCXT | `4.5.99` | `FUNCTIONALLY_TESTED` | 802.38 | `exchange=binanceusdm, has_ob=True` |
| orjson | `3.13.0` | `FUNCTIONALLY_TESTED` | 0.03 | `bytes=13` |
| DEAP | `1.4.4` | `FUNCTIONALLY_TESTED` | 1.64 | `version=1.4` |
| MAPIE | `1.6.0` | `FUNCTIONALLY_TESTED` | 64.45 | `version=1.6.0` |
| ta | `0.11.0` | `FUNCTIONALLY_TESTED` | 13.31 | `rsi=100.00` |
| QuantStats | `0.0.86` | `FUNCTIONALLY_TESTED` | 676.67 | `sharpe=-1.2926` |
| backtesting.py | `0.6.6` | `FUNCTIONALLY_TESTED` | 549.94 | `version=0.6.6` |
| VectorBT | `1.2.2` | `FUNCTIONALLY_TESTED` | 1617.59 | `version=1.2.2` |
| HTTPX | `0.28.1` | `FUNCTIONALLY_TESTED` | 0.0 | `version=0.28.1` |
| Pydantic | `2.14.4` | `FUNCTIONALLY_TESTED` | 0.0 | `version=2.14.4` |
| CatBoost | `N/A` | `MISSING` | 0.0 | `Not installed in backend/.venv` |
| Cryptofeed | `N/A` | `MISSING` | 0.0 | `Not installed in backend/.venv` |
| NautilusTrader | `N/A` | `MISSING` | 0.0 | `Not installed in backend/.venv` |
| HftBacktest | `N/A` | `MISSING` | 0.0 | `Not installed in backend/.venv` |

# Phase 58 — Volatility Forecasting Tournament

**Generated UTC:** `2026-12-26T05:29:04.227822+00:00`  
**Acceptance ID:** `p58acc-2910b80e6e6c`  
**SQLite `PRAGMA quick_check`:** `ok` (`p43_settlement_ledger=190`, `p35_immutable_predictions=5`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.8`, `execution_allowed=False`  
**Overall Verdict:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (`passed=25`, `failed=12`)

| Model | Measured Result |
| --- | --- |
| `PERSISTENCE_RV24` | `{"oos_mae_pct": 0.1873}` |
| `EWMA_94` | `{"oos_mae_pct": 0.1733}` |
| `PARKINSON_24` | `{"oos_mae_pct": 0.1608}` |
| `GARCH_1_1` | `{"converged": true, "next_1h_vol_pct": 0.3644, "oos_mae_vs_rv24_pct": 0.1914, "ms": 26.7}` |
| `LGBM_QUANTILE` | `{"oos_mae_q50_pct": 0.1523, "q10_q90_coverage": 0.6984, "quantile_crossing_rate": 0.0009}` |

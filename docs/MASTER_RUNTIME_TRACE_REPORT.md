# Master Runtime API Trace Report

**Generated UTC:** `2026-12-26T05:46:24.730263+00:00`  
**Python Runtime:** `3.13.17`  
**Disk Free:** `C: 105.51 GB` | `E: 37.67 GB`  
**SQLite:** `PRAGMA quick_check = ok`, `size=177.55 MB`, `sha256_16=7376ff90899b0747`  
**DuckDB:** `cf_candles=612,796` across `460` symbols, `size=92.26 MB`, `sha256_16=f9c9c19ef632e6d5`  
**Pytest Regression (37 suites, Phases 21–60):** **`192 passed in 4.57s`**  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`, `execution_allowed=False`

All **16** tested Phase 55–60 FastAPI routes returned HTTP 200 (`16/16`):

| Endpoint | HTTP Status |
| --- | --- |
| `/api/v1/simulation/status` | HTTP `200` |
| `/api/v1/simulation/accounts` | HTTP `200` |
| `/api/v1/simulation/acceptance` | HTTP `200` |
| `/api/v1/dependencies/status` | HTTP `200` |
| `/api/v1/research-lab/status` | HTTP `200` |
| `/api/v1/research-lab/agents` | HTTP `200` |
| `/api/v1/microstructure/status` | HTTP `200` |
| `/api/v1/microstructure/providers` | HTTP `200` |
| `/api/v1/regime/status` | HTTP `200` |
| `/api/v1/volatility/forecast` | HTTP `200` |
| `/api/v1/agents/status` | HTTP `200` |
| `/api/v1/strategy-arena/status` | HTTP `200` |
| `/api/v1/consensus/status` | HTTP `200` |
| `/api/v1/final-acceptance/status` | HTTP `200` |
| `/api/v1/final-acceptance/gates` | HTTP `200` |
| `/api/v1/final-acceptance/blockers` | HTTP `200` |

Placeholder scan (`TODO`/`FIXME`/`NotImplementedError`) across Phase 55–60 core/API modules: **`0` hits**.

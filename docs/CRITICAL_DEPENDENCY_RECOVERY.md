# Critical Dependency Recovery

**Generated UTC:** `2026-12-26T06:05:41.209479+00:00`  
**Baseline Commit:** `e09b79d` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (exploratory leads require prospective multi-regime validation before promotion)

Install attempt executed for `catboost`, `cryptofeed`, `nautilus_trader`, and `hftbacktest` in `backend/.venv` (Python `3.13.17` preserved). Also discovered `uv.exe` and `CPython 3.11.17` available locally for isolated research venvs.

```json
{
  "status": "DONE",
  "results": {
    "catboost": {
      "version": "1.2.10",
      "status": "FUNCTIONALLY_TESTED",
      "p0": 0.884
    },
    "cryptofeed": {
      "version": "3.0.5",
      "status": "IMPORT_AND_API_VERIFIED"
    },
    "nautilus_trader": {
      "version": "1.231.0",
      "status": "IMPORT_AND_API_VERIFIED"
    },
    "hftbacktest": {
      "version": "2.4.4",
      "status": "IMPORT_AND_API_VERIFIED"
    },
    "numpy_version": "2.2.6"
  }
}
```

Upstream `pip check` conflict remains documented: `ccxt 4.5.99` strictly pins `charset_normalizer==3.4.7`, while `htmldate 1.11.0` / `trafilatura 2.4.0` require `>=3.5.2/3.5.3`.

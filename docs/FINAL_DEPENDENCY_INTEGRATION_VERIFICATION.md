# Final Dependency Integration Verification

**Generated UTC:** `2026-12-26T06:22:07.690882+00:00`  
**Recovery Commit Baseline:** `f2f91c7` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Overall Acceptance Status:** **`MANUAL_SIGNAL_NOT_READY`** (`NO_VALIDATED_CHAMPION` / `NO_VALIDATED_ECONOMIC_EDGE` / Live signal: **`WAIT`**)

All 4 previously missing libraries are now installed and verified in `backend/.venv` (Python `3.13.17` preserved):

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

Documented `pip check` notes: `numpy` adjusted to `2.2.6` (vs `vectorbt 1.2.2` requesting `>=2.4.6`), and `ccxt 4.5.99` pins `charset_normalizer==3.4.7` (vs `htmldate`/`trafilatura >=3.5.2/3.5.3`). All 38 deterministic pytest suites pass.

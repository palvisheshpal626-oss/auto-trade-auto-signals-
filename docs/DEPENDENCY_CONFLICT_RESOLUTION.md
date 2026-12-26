# Dependency Conflict Resolution Status

**Generated UTC:** `2026-12-26T06:34:04.514598+00:00`  
**Baseline Commit:** `032c62b` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`**

All **31 / 31** audited libraries are installed in `backend/.venv` (Python `3.13.17` preserved). Two documented upstream pin mismatches remain isolated and non-blocking for the SHADOW worker:
1. `numpy 2.2.6` (required by `hftbacktest`/`nautilus_trader`) vs `vectorbt 1.2.2` (`>=2.4.6`).
2. `ccxt 4.5.99` (`charset_normalizer==3.4.7`) vs `htmldate 1.11.0` / `trafilatura 2.4.0` (`>=3.5.2/3.5.3`).

`uv.exe` and `CPython 3.11.17` are available locally for isolated environments when needed.

# Phase 06 — Runtime & Regression Verification

> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Final Verdict:** `NOT_READY_FOR_LIVE`

## Full 28-Suite `pytest` Regression
- Command: `python -m pytest <28 suites> -q --tb=short`
- Result: **`110 passed, 151 warnings in 28.69s`** (`exit code 0`).
- New Phase 06 suite: `backend/tests/test_phase06_regime.py` (`6/6` deterministic tests passed).
- Warnings: upstream library deprecations only (`hmmlearn` NumPy 2.5 `shape`, `sklearn` `C` → `alpha`, `pandas` `dayofweek` → `day_of_week`).

## Causal & Runtime Proofs
- `prefix_invariant_pass`: `true`
- `hmm_prefix_invariant`: `true` (`mode = CAUSAL_FORWARD_FILTERED_ONLY`)
- `GARCH(1,1)` BTCUSDT H1: `status = OK`, `forecast_vol_pct = 0.3869%` (`alpha = 0.0965`, `beta = 0.9017`)
- `ADWIN` drift BTCUSDT H1: `status = OK`, `drift_count = 0`
- Hysteresis BTCUSDT H1 (`min_confirm_bars = 3`): `53` raw flips → `15` confirmed flips (`71.7%` reduction)
- Live 5-major Binance USD-M Futures H1 scan: succeeded (`5/5` closed candles + funding fetched)

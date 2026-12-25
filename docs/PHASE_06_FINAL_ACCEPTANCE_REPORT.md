# Phase 06 — Final Acceptance Report

> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Final Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Win-Rate Target:** **`TARGET_NOT_ACHIEVED`**

## Deliverables Completed
1. **Multidimensional Causal Regime Engine:** `backend/app/crypto_futures/regime_intelligence.py` (`cf-causal-regime-v6.0.0`) — 7 independent dimensions, 17 primary labels, Kaufman ER, Choppiness Index, Wilder ADX/+DI/-DI, EMA flip rate, causal EWMA & optional `GARCH(1,1)`, strictly forward-filtered `GaussianHMM`, `River` `ADWIN` drift, causal z-score OOD detection, transition hysteresis, and explicit `UNCERTAIN` root-cause reasons.
2. **Real DuckDB Regime Research & Ablation:** `backend/app/crypto_futures/phase06_regime_research.py` — executed on unlocked backup (`430,423` candles, `3,961` breakout events across 5 majors × H1/H4) in `13s`. Output saved to `scratch/phase06_regime_research.json`.
3. **Deterministic Test Suite & Full Regression:** `backend/tests/test_phase06_regime.py` integrated into full **28-suite `pytest` regression: `110 passed, 151 warnings in 28.69s`**.
4. **Live 5-Major H1 Scan:** `BTCUSDT` (`STRONG_TREND_UP`), `ETHUSDT` (`TREND_UP`), `SOLUSDT` (`TREND_UP` + `LOW_POSTERIOR_CONFIDENCE`), `BNBUSDT` (`TREND_UP`), `XRPUSDT` (`STRONG_TREND_UP`).
5. **Documentation Suite:** All **28** `docs/PHASE_06_*.md` reports generated.

## Honest Quantitative Summary (`15 bps` 1x Cost, `n = 3,961`)
- `A_baseline_raw`: `n=3,961`, `WR 35.59%`, `E[R] -0.0767R`, `PF 0.891`, `Total -303.72R`, `MaxDD 368.63R`
- `B_plus_trend_regime`: `n=2,241`, `WR 34.69%`, `E[R] -0.0844R`, `PF 0.881`, `Total -189.11R`, `MaxDD 215.76R`
- `C_plus_no_choppy`: `n=2,237`, `WR 34.71%`, `E[R] -0.0839R`, `PF 0.882`, `Total -187.67R`, `MaxDD 214.32R`
- `D_plus_vol_filter`: `n=1,674`, `WR 33.49%`, `E[R] -0.1279R`, `PF 0.825`, `Total -214.08R`, `MaxDD 236.74R`
- **Strongest bucket discovered:** `EXTREME_VOLATILITY_EXPANSION` (`n=230`, `WR 40.53%`, `E[R] +0.1234R`, `PF 1.202`, `Total +28.39R`, `MaxDD 15.72R`).
- **2.0x Cost Stress (`30 bps`):** all variants negative (`-0.1932R` to `-0.2437R`).

## Open External Reminders
- GitHub repo `palvisheshpal626-oss/auto-trade-auto-signals-` was previously verified **PUBLIC** (`private: false`); flip to Private in GitHub Settings before pushing local review branch.
- Low disk space on `E:` (previously ~`4.62 GB` free) and pending Electron `desktop/dist/` rebuild.
- Phase 07 has **NOT** been started.

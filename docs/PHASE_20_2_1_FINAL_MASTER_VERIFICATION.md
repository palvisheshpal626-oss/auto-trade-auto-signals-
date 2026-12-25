# Phase 20.2.1 — Final Master Verification & Scorecard
**Date (UTC):** 2026-12-23T15:13Z | **Scope:** Phase 20.2.1 ONLY | **LIVE:** **`DISABLED`**

| Metric | Phase 20.2 | Phase 20.2.1 Verified | Status |
|---|---:|---:|---|
| `cf_scan_cycles` / `cf_signals` | `97 / 985` | **`100 / 1,020`** | `ACTIVE` |
| Stage A / Stage B hist / fresh | `517 / 327 / 127` | **`517 / 341 / 132`** | `PROGRESSIVE` |
| River AUC | `0.6468*` (LEAKY) | **`0.5351`** (leak-free, `13,111` blocked!) | **`FIXED`** |
| `LightGBM` `10F → 16F` Exp | `+0.0685R` | **`+0.1961R`** (`37.8%` WR) | **`IMPROVED`** |
| `HistGB` `10F → 16F` AUC | `0.5122` | **`0.5238`** | **`IMPROVED`** |
| OOF Stacking Ensemble | — | `AUC 0.4814` (rejected) | `HONEST` |
| Portfolio CVaR 95% / Kurtosis | — | `-1.409%` / `5.512` | `MEASURED` |
| `SHADOW` resolved / clusters | `30 / 23` | **`30 / 23`** (`40%`, `-0.1051R`) | `IN_PROGRESS` |
| Calibration / `70–80%` / `LIVE` | `UNAVAILABLE / NOT_ACHIEVED / DISABLED` | **`UNAVAILABLE / NOT_ACHIEVED / DISABLED`** | `SAFE` |

# Phase 20.2.2 — Final Master Verification & Scorecard
**Date (UTC):** 2026-12-23T15:27Z | **Scope:** Phase 20.2.2 ONLY | **LIVE:** **`NOT_READY_FOR_LIVE`**

| Metric | Phase 20.2.1 | Phase 20.2.2 Verified | Status |
|---|---:|---:|---|
| `cf_scan_cycles` / `cf_signals` | `100 / 1,020` | **`103 / 1,053`** | `ACTIVE` |
| Stage B hist / fresh 6h window | `341 / 132` | **`349 / 123`** | `PROGRESSIVE` |
| `HistGB` AUC / raw BSS | `0.5238 / -0.0070` | **`0.5280 / -0.0008`** | **`IMPROVED`** |
| `HistGB` Top-10% Exp (`n=261`) | `+0.0635R` | **`+0.1361R` (`38.31%` WR)** | **`IMPROVED`** |
| `LightGBM` AUC / raw BSS | `0.5162 / -0.0091` | **`0.5196 / -0.0019`** | **`IMPROVED`** |
| `Qlib` / `RD-Agent` | `NOT_INTEGRATED` | **`BLOCKED_NO_PYTHON_3_11_RUNTIME`** | `HONEST` |
| `SHADOW` resolved / clusters | `30 / 23` | **`30 / 23`** (`185` expired cleanly) | `ACTIVE` |
| Calibration / `70–80%` / `LIVE` | `UNAVAILABLE / NOT_ACHIEVED / DISABLED` | **`UNAVAILABLE / NOT_ACHIEVED / DISABLED`** | `SAFE` |

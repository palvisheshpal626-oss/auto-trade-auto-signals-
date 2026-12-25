# Phase 19.1 — Baseline and Root-Cause Report

**Timestamp (UTC):** 2026-12-23T07:38Z  
**Execution Environment:** `SHADOW` / `DATA_ONLY` | `live_trading_enabled = false` | `real_trading_authorized = false`  
**Database Backups Created:**
- `E:\AI tool for tr\data\backups\pre_phase19_1_20261223_125159\trading_system.db` (`124,284,928` bytes)
- `E:\AI tool for tr\data\backups\pre_phase19_1_20261223_125159\research.duckdb` (`25,702,400` bytes)

## 1. Fresh Pre-Phase-19.1 Live Baseline (`2026-12-23T07:21Z`)

| Metric | Historical Phase 18.2 Report | Fresh Pre-19.1 Live Value |
|---|---:|---:|
| Eligible Crypto contracts | `517` | `517` (`983` discovered, `466` excluded) |
| Detailed window analyzed | `37` (`7.16%`) | `88` (`17.02%`, `89` hist., `429` remaining, `0` failed) |
| DuckDB `cf_candles` rows | `108,887` | `108,887` (`4,501–4,502` H1, `3,000–3,003` M15) |
| Fincept clean-room modules | `10/10 AVAILABLE` | `10/10 AVAILABLE` (`cf-fincept-cleanroom-v1.1.0`) |
| Total `cf_signals` | `245` | `369` (`38 LONG`, `40 SHORT`, `291 WAIT`) |
| Resolved SHADOW outcomes | `11` (`5W/6L`) | `11` (`5W/6L`, `45.45%` WR, `+0.3978R` exp, `PF 1.711`, `DD 4.0814R`) |
| Calibration progress | `11/30` | `11/30` (`UNAVAILABLE`, promo floor `60`) |
| `mt5_synced_deals` / `m19_trades` / `exch_orders` | `27 / 16 / 0` | `27 / 16 / 0` (**untouched**) |

## 2. Root Causes Identified

1. **Limited historical bar depth:** `4,500` H1 / `3,000` M15 bars covered too few market regimes, allowing small-sample (`15–32` trade) `VALIDATED_OOS` artifacts.
2. **No Stage A lightweight full-universe screen:** Detailed per-symbol fetching only covered `17%` of the `517` eligible contracts.
3. **Blended LONG+SHORT validation:** Aggregating directions masked strong asymmetry (`SHORT_VALIDATED = 66` vs `LONG_VALIDATED = 6`).
4. **Hardcoded string in MOTI conflict handler:** `voice/intelligence.py:1249` previously stated `"0 strategies achieved VALIDATED_OOS"` (fixed to read live counts dynamically).

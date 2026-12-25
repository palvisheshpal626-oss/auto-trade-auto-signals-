# CRYPTO FUTURES SIGNAL CLARITY & PERFORMANCE REPAIR REPORT

**Date:** 2026-12-25  
**Base Commit:** `9b825148d07e6a67ebf8bd1ed4ee8fb39e2d401a` (`main`)  
**Repair Branch:** `fix/cf-signal-clarity-and-performance`  
**Pre-Change Backup:** `E:\AI tool for tr\data\backups\pre_cf_clarity_20261225_092312\trading_system.db` (`171,003,904` bytes)  
**Data Provider:** `binance_futures_public` (USD-M Perpetual Futures)  
**Safety Locks:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false`

---

## 1. Current Baseline & Live Signal Trace (Before Repairs)

- **Live Backend:** `http://127.0.0.1:8000` (`PORT_8000=UP HTTP 200`, `3,416` bytes)
- **Representative Traced Signals (SQLite `cf_signals`):**
  - **`BTCUSDT` (`M15`):**
    - `cfs-5537424b18`: `WAIT` / `CF_MTF_CONFLUENCE` / `WAITING_FOR_CONFIRMATION` (`rank=54.99`, `cal_status=PRELIMINARY_CALIBRATION`).
    - `cfs-3480a8594a`: `LONG` / `CF_ORDERFLOW_CONFIRMATION` / `ACTIVE` (`entry=49421.2`, `sl=49080.34`, `tp1=49932.48`, `tp2=50239.25`, `rr1=1.5`, `rr2=2.4`, `cal_status=PRELIMINARY_CALIBRATION`).
    - `cfs-65a7102436`: `LONG` / `CF_PULLBACK_CONTINUATION` / `ACTIVE` (`entry=49421.2`, `sl=49080.34`, `tp1=49966.57`, `tp2=50307.42`, `rr1=1.6`, `rr2=2.6`, `cal_status=PRELIMINARY_CALIBRATION`).
  - **`ETHUSDT` (`M15`):**
    - `cfs-f50763d2c9`: `WAIT` / `CF_MTF_CONFLUENCE` / `WAITING_FOR_CONFIRMATION` (`rank=54.96`).
    - `cfs-5baeb19762`: `LONG` / `CF_PULLBACK_CONTINUATION` / `REJECTED` (`entry=1565.16`, `sl=1555.03`, `tp1=1581.36`, `tp2=1591.49`, `rr1=1.6`, `rr2=2.6` — negative OOS expectancy `-0.4513R`).
  - **`WETUSDT` (`M15`, rejected stale sample):**
    - `cfs-c675806cdb`: `LONG` / `REJECTED` (`Quote data_state=STALE (not fresh live).`, `rr1=1.6`).

## 2. Root Causes Found & Exact Fixes Implemented

1. **Brittle 15-Call `Promise.all` Dashboard Refresh ([page.tsx](file:///E:/AI%20tool%20for%20tr/frontend/src/app/crypto-futures/page.tsx)):**
   - **Root cause:** `loadAll()` awaited all 15 endpoints inside a single `Promise.all([...])` with no `AbortController`, no request timeout, no stale-response overwrite protection, and no overlap guard. A single failing/slow research endpoint prevented scanner & signal data from updating.
   - **Fix:** Replaced with **`Promise.allSettled`**, added `AbortController` + per-request `12s` timeout, added `reqSeqRef` monotonic sequence guard, added `inFlightRef` overlapping-poll guard, preserved successful endpoint updates during partial failures, added explicit partial-failure banner (`Partial refresh failure (k/15): ...`), and imported `useRef`.
2. **Contradictory Calibration Rejection Strings ([signal_store.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/signal_store.py)):**
   - **Root cause:** Live SQLite records showed `"Calibrated probability UNAVAILABLE (126/30 resolved forward trades)."` even though `cal_status = PRELIMINARY_CALIBRATION` and `126 >= 30`.
   - **Fix:** Added `format_calibration_rejection_reason(cal_status, sample_size, min_floor)` producing exact, non-contradictory messages for `PRELIMINARY_CALIBRATION`, `BACKTEST_OOS_ONLY`, `UNAVAILABLE` (`n < floor`), and `n >= floor` quality-check failures.
3. **Diagnostic Payload Finding (Unchanged):**
   - `GET /api/v1/crypto-futures/opportunity-view?include_history=true&limit_signals=500` returned **`5,051,800` bytes (`5.05 MB`)** and `GET /api/v1/crypto-futures/overview` returned **`736,668` bytes (`737 KB`)**. Follow-up pagination/slim projection is recommended to reduce polling overhead.
4. **Targeted Regression Tests ([test_cf_clarity_repair.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_cf_clarity_repair.py)):**
   - Verifies non-contradictory calibration messages across all 4 states and asserts `page.tsx` uses `Promise.allSettled`, `AbortController`, `reqSeqRef`, `inFlightRef`, and has zero `await Promise.all([`.

## 3. Live API, Coverage & Reconciliation Evidence

| Endpoint / Metric | Verified Result |
|---|---|
| `GET /api/v1/crypto-futures/overview` | `HTTP 200` (`736,668` B) |
| `GET /api/v1/crypto-futures/opportunity-view?...` | `HTTP 200` (`5,051,800` B) |
| `GET /api/v1/crypto-futures/coverage` | `HTTP 200` (`1,372` B) |
| `GET /api/v1/crypto-futures/conflicts` | `HTTP 200` (`81` B — zero active conflicts!) |
| `GET /api/v1/crypto-futures/signals?limit=5` | `HTTP 200` (`19,571` B) |
| `cf_scan_cycles` | **`147`** (latest `2026-12-25T03:53:23.984637+00:00`) |
| `cf_signals` | **`1,646`** |
| `cf_coverage_symbols` | **`413 / 517`** (`410 OK`, `2 STALE`, `1 FAILED`) |
| `cf_settlement_cursor` | `[[1, 2, "2026-12-25T03:42:40.784029+00:00"]]` |
| Historical preservation | `mt5_synced_deals=27`, `m19_trades=16`, `m19_orders=28`, `exch_orders=0` |

## 4. Test & Build Results

- **Targeted `pytest` (`test_cf_clarity_repair.py`, `test_master_directive.py`, `test_master_quant_integration.py`):** **`14 passed, 0 failed in 20.85s`**.
- **Frontend `tsc --noEmit` & `npm run build`:** **`exit 0`** (`27/27` static routes compiled in `13.9s`, `/crypto-futures` `13.4 kB`).

## 5. Honest Verdicts

- **Implementation Verdict:** **`IMPLEMENTED`** (brittle `Promise.all` refresh repaired; contradictory calibration rejection string repaired; targeted tests added).
- **Runtime Verdict:** **`RUNTIME_VERIFIED`** (`5/5` API endpoints `HTTP 200`, `147` scan cycles, `410 OK / 2 STALE / 1 FAILED`, `0` active conflicts).
- **Performance Verdict:** **`TARGET_NOT_ACHIEVED`** (the `80%` win-rate objective is **NOT** achieved; `BTCUSDT`/`ETHUSDT` active setups still show `TP1 R:R` of `1.50–1.60` below `1.80`, and fresh prospective `SHADOW` cohort validation remains pending).
- **LIVE-Readiness Verdict:** **`NOT_READY_FOR_LIVE`**.

## 6. Remaining Open Items

1. Slim down `opportunity-view` (`5.05 MB`) and `overview` (`737 KB`) API payloads for fast 15s polling.
2. Complete remaining `104` eligible contracts coverage (`413 / 517` analyzed).
3. Redesign setup construction (structure/retest entry + liquidity targets) to naturally achieve `min_reward_risk = 1.80` without widening stops or pushing targets mechanically.
4. Accumulate fresh prospective `SHADOW` cohorts for `LONG_CATBOOST_ER_16F` / `SHORT_LGB_ER_16F` and probability calibration quality (`BSS > 0`).
5. Rebuild Electron desktop installer (`desktop/dist/`) once frontend changes are finalized and switch GitHub repo visibility from **Public** to **Private**.

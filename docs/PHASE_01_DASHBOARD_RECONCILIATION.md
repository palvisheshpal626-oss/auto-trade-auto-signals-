# PHASE 01 — DASHBOARD RECONCILIATION

- **Refresh Reliability Repaired (`717261f`, [page.tsx](file:///E:/AI%20tool%20for%20tr/frontend/src/app/crypto-futures/page.tsx)):** Replaced single 15-call `Promise.all` with `Promise.allSettled`, `AbortController` + `12s` per-request timeout, `reqSeqRef` stale-response guard, `inFlightRef` overlap guard, and partial-failure banner.
- **Calibration Contradiction Repaired (`717261f`, [signal_store.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/signal_store.py)):** Replaced contradictory `"UNAVAILABLE (126/30)"` text with `format_calibration_rejection_reason()`.
- **Unified Snapshot Contract ([data_quality.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/data_quality.py)):** `build_unified_market_snapshot()` explicitly separates `instrument_scope` (per-instrument) from `signal_scope` (raw opinions vs unique opportunities).
- **Exact Live `cf_signals` Reconciliation (`1,654` total):**
  - `LONG`: `20` ACTIVE, `156` EXPIRED, `18` REJECTED, `34` SL_HIT, **`37` TP2_HIT**
  - `SHORT`: `3` ACTIVE, `86` EXPIRED, `3` REJECTED, `36` SL_HIT, **`3` TP2_HIT**
  - `WAIT`: `1,210` EXPIRED, `48` WAITING_FOR_CONFIRMATION
  - **Active Conflicts (`/conflicts` API):** **`0`**

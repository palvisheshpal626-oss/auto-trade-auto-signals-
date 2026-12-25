# M02 Market Scanner Full Audit Report

**Date:** 2026-12-20 (Sunday — MT5 weekend close)  
**Audit Endpoint:** `GET /api/v1/scanner/audit-summary` (`HTTP 200`)  
**MT5 Scan Cycle ID:** `m02-6efee41b`

---

## 1. Key Audit Finding: Discovery != Scanned != Analyzed

Prior to this repair, M02 reported `coverage_funnel.analyzed = count(ACTIVE | WATCH)` (conflating tick status with chart/TA analysis), had no `scan_id`, no `failure_reasons` histogram, no `selected_count` vs `data_ok_count` vs `data_failed_count`, and did not surface external Crypto/Forex scanning in `/scanner`.

Also discovered and fixed in `backend/app/scanner/engine.py`:
- `self.registry.total_discovered()` threw `AttributeError` when the catalog was empty during unit tests -> replaced with `len(self.registry.all_symbols())`.

---

## 2. M02 MT5 Broker Scanner — Live 11-Stage Audit (`m02-6efee41b`)

| Stage / Metric | Exact Live Value | Notes |
|---|---|---|
| 1. Discovered (`total_discovered`) | `13,087` | MT5 broker symbols only (`MetaQuotes-Demo`) |
| 2. Selected (`selected_count`) | `350` | Rotating priority batch (`batch_number: 23`, `universe_cursor: 9024`) |
| 3. Actually Tick-Scanned (`total_scanned`) | `350` | `unique_scanned_count: 6,730`, `remaining_in_universe: 6,357` |
| 4. Historical Checkpoints (`historical_available_count`) | `30` | Symbols with M01 M15 SQLite checkpoint |
| 5. Live Tick Data OK (`data_ok_count`) | `0` | Sunday broker close |
| 6. Tick Data Failed/Missing (`data_failed_count`) | `350` | See exact failure reasons below |
| 7. Market Closed (`market_closed_count`) | `59` | Classified `MARKET_CLOSED` |
| 8. Stale (`stale_count`) | `0` | Stale ticks counted in rejection reasons |
| 9. Unsupported (`unsupported_count`) | `0` | |
| 10. Rejected / Untradeable (`untradeable_count`) | `350` | `tradable_count: 0`, `active_forex: 0`, `active_crypto: 0` |
| 11. TA / Pattern Analysis Completed (`analysis_completed_count`) | `0` | M02 tick-loop does **not** perform chart TA or pattern detection |
| Latest Cycle Duration | `1063.85 ms` | `scheduler_running: true` |

### Exact Aggregated Failure / Rejection Reasons (`m02-6efee41b`)

```json
{
  "No tick data available from M01.": 289,
  "Missing or stale broker tick timestamp.": 58,
  "Market session closed (BROKER_RESTRICTED).": 1,
  "Abnormal spread ratio: 85.5385 > 0.05": 1,
  "Stale tick: age 4587054.75s > 10.0s.": 1,
  "Abnormal spread ratio: 8899.9231 > 0.05": 1,
  "Stale tick: age 4579476.70s > 10.0s.": 1
}
```

---

## 3. Unified Downstream Pattern & Signal Audit

| Engine | Exact Live Counts |
|---|---|
| Pattern Scanner (`pat-scan-41bb4ec3`) | `total_supported: 16,003`, `total_selected: 11`, `instruments_scanned: 11`, `instruments_waiting: 15,992`, `data_ok_series: 33`, `data_failed_series: 0`, `analysis_completed_series: 33`, `patterns_detected: 295` (`116` confirmed, `177` unconfirmed, `2` invalidated, `126` bullish, `123` bearish) |
| Unified Signal Engine (`mm_unified_signals`) | `total: 8`, `buy: 0`, `sell: 2`, `wait: 6`, `active: 6`, `rejected: 2`, `expired: 0`, `demo_approved_count: 0` |
| SQLite Reconciliation | `mm_detected_patterns=295` (exact match with in-memory `295`), `mm_unified_signals=8`, `mt5_synced_deals=27`, `m19_trades=16` |

SQLite `executescript()` rollback warnings across `multi_market.py`, `pattern_scanner.py`, and `signal_engine.py` were fixed by calling `conn = sqlite._connect()` directly instead of inside `sqlite.transaction()`.

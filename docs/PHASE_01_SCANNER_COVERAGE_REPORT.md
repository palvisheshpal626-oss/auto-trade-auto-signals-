# PHASE 01 — SCANNER COVERAGE REPORT

Live verified snapshot (`2026-12-25T03:58Z`, `GET /api/v1/crypto-futures/coverage`):

| Metric | Value | Scope |
|---|---:|---|
| Total Discovered | `983` | Exchange-wide |
| Eligible USDT-M Perpetuals | `517` | Eligible universe |
| Excluded | `466` | Non-USDT / Settling / TradFi / Delivery |
| Stage A Screened (`cf_universe_screen`) | **`517` (`100.0%`)** | Full eligible screen |
| Historically Analyzed Stage B (`cf_coverage_symbols`) | **`413`** (`410 OK`, `2 STALE`, `1 FAILED`) | Ever analyzed |
| Fresh Stage B (`6h` window) | **`30` (`5.8%`)** | Current 6h SLA |
| Stale Stage B (`>6h`) | **`382`** | Needs refresh |
| Remaining in 6h Window | **`487`** | Est. `2,603.5s` (`~43 min`) |
| `rr_cursor` / `cycle_count` | `273` / `115` | Persistent scheduler |
| `cf_settlement_cursor` | `[[1, 2, "2026-12-25T03:42:40Z"]]` | Persistent open-signal rotation |

> **Target D (`>=95%` fresh Stage B within 6h):** **NOT achieved yet** (`5.8%` fresh in current window). Increasing batch size or reducing scan interval within the `1800` weight soft cap is required to hit 95% continuously.

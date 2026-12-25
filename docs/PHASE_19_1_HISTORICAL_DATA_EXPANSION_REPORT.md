# Phase 19.1 — Historical Data Expansion Report

**Timestamp (UTC):** 2026-12-23T07:38Z  
**Archive:** `E:\AI tool for tr\data\duckdb\research.duckdb`  
**Dataset Version Hash:** `duckdb-exp-4b93ab118cc85666`  
**Backup:** `E:\AI tool for tr\data\backups\pre_phase19_1_20261223_125159\research.duckdb`

## 1. Real Closed Binance USD-M Candle Expansion (`+143,982` Net New Bars)

| Table | Before Phase 19.1 | After Phase 19.1 | Delta |
|---|---:|---:|---:|
| `cf_candles` (total) | `108,887` | **`252,869`** | **`+143,982`** |
| `cf_funding_history` | `8,383` | `8,383` | `0` (column-order mismatch; existing rows preserved) |
| `cf_oi_history` | `5,727` | `5,727` | `0` (prospective collection active) |
| `cf_liquidations` | `1,657` | `1,704` | `+47` |

## 2. Per-Symbol Core Expansion (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT`)

| Timeframe | Before | After | Net New / Symbol |
|---|---:|---:|---:|
| `H1` | `4,501–4,502` | **`15,000`** | `+10,498–10,499` |
| `M15` | `3,000–3,003` | **`15,000`** | `+11,997–12,000` |
| `H4` | `202` | **`5,202`** | `+5,000` |
| `D1` | `201` | **`1,500`** | `+1,299` |

## 3. Data Quality & Limitations

- Zero fabricated historical candles, Open Interest, or liquidation rows.
- Deduplicated via `INSERT OR IGNORE` on primary key; only closed candles (`close_time_ms < now_ms`) ingested.
- Minor open item: `cf_funding_history` backfill insert had a column-order mismatch and must map explicit column names in a follow-up patch (`8,383` existing rows untouched).

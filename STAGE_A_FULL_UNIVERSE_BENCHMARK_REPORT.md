# Stage A Full-Universe Benchmark & Virtual Trade Lifecycle Report

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `6ca5180`
**New Module:** `backend/app/crypto_futures/stage_a_screener.py` (persists to `cf_stage_a_quotes` using 3 batch Binance USD-M endpoints: `/fapi/v1/ticker/24hr`, `/fapi/v1/ticker/bookTicker`, `/fapi/v1/premiumIndex`; keeps quote freshness strictly separate from Stage B analysis timestamps).

## 1. Three Genuine Live Full-Universe Stage A Benchmarks (`2026-12-26T16:11Z`)

| Cycle | HTTP Calls | Duration (ms) | Throughput (sym/s) | Screened | Fresh Quotes (`≤60s`) | Liquid (`≥$10M`) | Missing Books | Persisted |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `1` | `3` | **`2,465.78`** | **`314.7`** | **`776`** | **`694`** | `121` | `0` | `True` |
| `2` | `3` | **`4,062.08`** | **`191.0`** | **`776`** | **`695`** | `121` | `0` | `True` |
| `3` | `3` | **`3,450.53`** | **`224.9`** | **`776`** | **`694`** | `121` | `0` | `True` |

- **Speedup vs rotating 10-symbol Stage B loop (`~48 s / 10 sym` ≈ `41 min` sweep):** **~600–1,000× faster** for Stage A quote discovery/screening.
- **Honesty lock:** Stage A **never** modifies `cf_symbol_analyses.analyzed_at_utc`; Stage B deep analysis freshness remains separate (`20 / 473` fresh at `6ca5180`).

## 2. Priority 6 — Zero Closed Virtual Trades Investigation

- Live `ETHUSDT` mark price: **`1576.20`** (`2026-12-26T16:11Z`).
- Open `C01` position (`lvb-C01-ETHUSDT-H1-1798261200000`): SL **`1528.8784`** (`-3.00%`), TP **`1622.4832`** (`+2.94%`) → **`in_range_no_exit_yet = True`**.
- All **`12`** `ENTRY_PENDING` rows (`1558.40` – `1575.80`) are `ETHUSDT LONG` entries deferred/pending under shared-symbol exposure control.
- **Conclusion:** **Zero lifecycle defects** — price simply has not reached SL or TP yet.

## 3. Immutable Safety Locks & Readiness

`shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false` | **No public GitHub push** | **No Phase 61** | **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**.

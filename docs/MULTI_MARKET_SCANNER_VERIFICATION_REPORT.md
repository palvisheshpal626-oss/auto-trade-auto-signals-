# Multi-Market Scanner Verification Report

**Date:** 2026-12-20  
**Endpoint:** `GET /api/v1/data-intelligence/multi-market/overview` & `GET /api/v1/data-intelligence/multi-market/scanner`

---

## 1. Live Scanner Group Results (`2026-12-20T10:14Z`)

| Scanner Group | Provider | Available | Scanned | OK | Skipped | Failed | Stale | Duration (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `CRYPTO_SPOT` | `binance_spot_public` | `1,393` | `80` | `79` | `1,313` | `0` | `1` | `2,571.8` |
| `CRYPTO_FUTURES` | `binance_futures_public` | `828` | `80` | `80` | `748` | `0` | `0` | `527.3` |
| `FOREX_BIQUOTE` | `biquote_market_data` | `695` | `100` | `25` | `595` | `0` | `75` | `1,358.5` |
| `MT5_BROKER` | `mt5_broker_terminal` | `13,087` | `350` | `0` *(Sunday closed)* | `12,737` | `0` | `0` | `1,402.97` |
| **Combined Universe** | **4 Groups** | **`16,003`** | **`610`** | **`184`** | **`15,393`** | **`0`** | **`76`** | — |

*(Note: `totals.sampled_open_markets = 185`, `sampled_closed_markets = 75`, `sampled_stale_markets = 76`; `1` Spot symbol `BFUSDUSDT` reported age > 180s alongside `75` closed Sunday FX/CFD symbols.)*

---

## 2. Streaming, Rate-Limit & Concurrency Verification

- **Binance Spot WebSocket:** `wss://data-stream.binance.vision/ws/!miniTicker@arr` — `CONNECTED`, `591` symbols streaming continuously with live UTC timestamp.
- **Binance Futures:** `REST_FALLBACK` (`fapi.binance.com` `2,400 weight/min` limit; `80` contracts + `premiumIndex` completed in `527.3ms`).
- **biquote.io:** Uses chunked `/api/latest` batching (≤100 repeated `symbols` params per call, well within `15,000 req/min/IP`).
- **MT5 Broker:** Delegates directly to existing M02 `MultiMarketScannerEngine` (no duplicate IPC connections).
- **Persistence:** `mm_instruments` (`2,916` external rows), `mm_scan_cycles` (`6`), `mm_scan_results` (`260`).

---

## 3. Known Limitations

- Initial automated batches prioritize top-liquidity pairs (`80` Spot, `80` Futures, `100` biquote, `350` MT5) to stay polite to free public rate limits rather than hitting 16,003 symbols simultaneously.
- On Sunday (`2026-12-20`), `MT5_BROKER` and biquote Forex markets are closed until ~22:00 UTC.

# Crypto Market Intelligence Report

**Date:** 2026-12-20  
**Providers:** `binance_spot_public` (`data-api.binance.vision`) & `binance_futures_public` (`fapi.binance.com`)  
**Mode:** Read-Only Public Market Data (No API Keys, No Orders)

---

## 1. Dynamic Instrument Discovery

- **Binance Spot (`TRADING` + `SPOT`):** **`1,393`** symbols discovered dynamically via `GET /api/v3/exchangeInfo?symbolStatus=TRADING&permissions=SPOT`.
- **Binance USDⓈ-M Futures (`TRADING`):** **`828`** active `TRADING` contracts discovered dynamically via `GET /fapi/v1/exchangeInfo` (out of `977` total symbols in `exchangeInfo`).
- **Live Spot WebSocket Stream:** `wss://data-stream.binance.vision/ws/!miniTicker@arr` — **`CONNECTED`**, **`591`** symbols streaming continuously (`2026-12-20T10:14:14Z`).
- **Futures WebSocket Stream:** `wss://fstream.binance.com/ws/btcusdt@markPrice@1s` timed out during verification, so Futures operates cleanly on **`REST_FALLBACK`** (`527.3ms` for 80-contract full batch scan + `premiumIndex`).

---

## 2. Live BTCUSDT Spot vs. USDⓈ-M Futures Verification (`2026-12-20T10:14Z`)

| Metric | Spot (`binance_spot_public`) | USDⓈ-M Futures (`binance_futures_public`) |
|---|---|---|
| Mid Price | `46,381.325` | `46,358.85` |
| Mark Price | N/A | `46,358.90` |
| Basis vs. Spot | — | **`-0.0485%`** |
| Funding Rate (8h) | N/A | **`0.0001`** (`+0.01%`) |
| Open Interest | N/A | **`113,141.66`** (contracts) |
| Global L/S Account Ratio | N/A | **`1.9967`** |
| L2 Order-Book Imbalance (Top 20) | **`+0.9151`** | Supported via `/fapi/v1/depth` |
| Recent-Trade Aggressor Imbalance | **`+0.6170`** (`isBuyerMaker`) | N/A |
| H1 Regime / RSI14 / ADX14 | `TRANSITIONAL` / `40.73` / `23.85` | Separate klines supported |
| Volume Type | `EXCHANGE_BASE` (real) | `EXCHANGE_FUTURES_CONTRACTS` (real) |

---

## 3. Top Live 24h Spot Movers (Scanner Snapshot)

- `WOOUSDT`: `-28.51%` (spot `\$0.0088`)
- `RESOLVUSDT`: `+23.06%` (spot `\$0.01142`)
- `EDENUSDT`: `-18.65%` (spot `\$0.06858`)
- `BARDUSDT`: `+17.64%` (spot `\$0.0927`)

---

## 4. Known Limitations & Safety Boundaries

- **Liquidation stream:** Unavailable (not inferred from price).
- **BTC dominance:** Unavailable (no verified free endpoint in supplied PDFs).
- **Binance Account PDF endpoints (`/fapi/v2/account`, `/fapi/v3/balance`, `/fapi/v1/income`, etc.):** Strictly require `X-MBX-APIKEY` + HMAC signature (verified HTTP `401` without key); kept disabled.
- All crypto intelligence outputs are strictly **read-only analytical data** (`execution_eligible = false`).

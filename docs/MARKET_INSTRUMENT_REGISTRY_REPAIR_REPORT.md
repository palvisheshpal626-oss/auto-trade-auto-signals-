# Market Instrument Registry Repair Report

**Date:** 2026-12-20  
**Project:** `E:\AI tool for tr`

---

## 1. Root Causes Found

1. **Trading Workspace Crypto Dropdown Empty (`executableOnly` Filter):**
   - `frontend/src/app/trading/page.tsx:554` passed `executableOnly` to `<GlobalMarketSelector>`.
   - `MetaQuotes-Demo` has zero MT5 broker Crypto CFDs, and all external Crypto venues (`Binance Spot`, `Binance Futures`, `Kraken Spot`, `Coinbase Spot`) are `execution_available: false` (`DATA_ONLY`).
   - Result before fix: `GET /api/v1/market/registry?category=ALL_CRYPTO&executable_only=true` returned **`total: 0, instruments: []`**.
2. **Truncated External Catalogs in `MarketRegistryService`:**
   - `backend/app/market_data/registry.py` only read `src.supported_instruments` (first `25` symbols) instead of the full dynamically discovered catalogs inside `data_intelligence.multi_market.instruments`.
3. **Generic Broker Label:**
   - `broker_name` resolved to `"MT5 Broker"` because `server` sits inside `mt5_health["account"]["server"]` (`"MetaQuotes-Demo"`).
4. **Missing Registry Fields:**
   - Added `provider`, `original_symbol`, `supported_timeframes`, `historical_available`, and `live_available` without merging execution specs across venues.

---

## 2. Files Modified

- `backend/app/market_data/registry.py` (including fixing a caught Pydantic `string` → `str` typo during testing).
- `frontend/src/lib/marketRegistry.tsx`
- `frontend/src/app/trading/page.tsx` (removed `executableOnly` on chart selector; added hard `!isExecutionEnabled` guard in `submitOrder()` and `DATA_ONLY` badge).

---

## 3. Live Verification (`2026-12-20T10:32Z`)

- `broker_name`: **`MetaQuotes-Demo`**
- `registry_total`: **`16,009`**
- `categories`: `FOREX: 324`, `CRYPTO: 115`, `CRYPTO_SPOT: 1,399`, `CRYPTO_PERPETUAL: 828`, `COMMODITY_CFD: 60`, `INDEX_CFD: 39`, `EQUITY_CFD: 12,922`, `OTHER: 322`
- `exchanges`: `['Binance Futures', 'Binance Spot', 'Coinbase Spot', 'Kraken Spot', 'MT5', 'biquote.io']`
- `ALL_CRYPTO` (`executable_only=false`, chart workspace): **`2,342`** instruments (Binance Spot `1,393`, Binance Futures `828`, plus Kraken/Coinbase/biquote).
- `ALL_CRYPTO` (`executable_only=true`, broker order entry): **`0`** (external symbols strictly blocked from MT5 execution!).

---

## 4. Test Results & Limitations

- `tests/test_chart_pattern_signal_pipeline.py::test_registry_exposes_full_external_crypto_and_mt5_broker_name` — **PASSED** (`4 passed in 0.54s`).
- External non-MT5 venues remain strictly `DATA_ONLY` (`execution_available: false`); order placement requires authorized MT5 broker symbols.

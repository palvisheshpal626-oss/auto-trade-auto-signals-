# Crypto & Forex Scanner Verification Report

**Date:** 2026-12-20  
**Sources:** `GET /api/v1/scanner/audit-summary` and `POST /api/v1/scanner/patterns/scan?timeframes=M15,H1,H4`

---

## 1. Multi-Market Provider Scan Groups (Live, Independent of MT5 Crypto CFDs)

| Market Group | Provider | Scan ID | Discovered | Scanned | Succeeded (Valid) | Stale | Failed | Skipped (Waiting) | Duration (ms) | Opportunity Count |
|---|---|---|---|---|---|---|---|---|---|---|
| `CRYPTO_SPOT` | `binance_spot_public` | `mm-spot-24dfd4e5` | `1,393` | `80` | `79` | `1` | `0` | `1,313` | `2,722.5` | `0` |
| `CRYPTO_FUTURES` | `binance_futures_public` | `mm-fut-1fe9b182` | `828` | `80` | `80` | `0` | `0` | `748` | `1,527.2` | `0` |
| `FOREX_BIQUOTE` | `biquote_market_data` | `mm-fx-281a893c` | `695` | `100` | `25` | `75` | `0` | `595` | `2,190.4` | `2` |
| `MT5_BROKER` | `mt5_broker_terminal` | `m02-6efee41b` | `13,087` | `350` | `0` | `0` | `0` | `12,737` | `1,063.85` | `0` |

*Total supported universe across all 4 groups: `16,003` (`1,393 + 828 + 695 + 13,087`).*

---

## 2. Deep Candle + Pattern + Analysis Scan (`pat-scan-41bb4ec3`)

11 instruments × 3 timeframes (`M15`, `H1`, `H4`) = **33 series**:

- **Crypto Spot (`binance_spot_public`):** `BTCUSDT`, `ETHUSDT`, `1INCHUSDT`, `SOLUSDT`, `BNBUSDT` (5 × 3 = 15 series)
  - Does **not** depend on MT5 login or MT5 Crypto CFDs.
  - `1INCHUSDT` (`M15`, `binance_spot_public`) detected **7** patterns: `BEARISH_MARUBOZU`, `DRAGONFLY_DOJI`, `GRAVESTONE_DOJI`, `LH_LL_DOWNTREND`, `DOJI`, `DOUBLE_TOP`, `TRIPLE_TOP`.
- **Crypto Futures (`binance_futures_public`):** `BTCUSDT`, `ETHUSDT` (2 × 3 = 6 series)
- **Forex (`biquote_market_data`):** `EURUSD`, `GBPUSD`, `USDJPY` (3 × 3 = 9 series)
  - Market closed on Sunday -> stale-data protection automatically flagged `closed_instruments: 4`, `stale_instruments: 4` (including `XAUUSD` MT5) and downgraded confirmed patterns on closed feeds to `UNCONFIRMED`.
- **MT5 Broker (`mt5_broker_terminal`):** `XAUUSD` (1 × 3 = 3 series)

### Series Completion Summary

- `data_ok_series`: `33`
- `data_failed_series`: `0`
- `analysis_completed_series`: `33`
- `patterns_detected`: `295` (persisted in SQLite `mm_detected_patterns`: **exact match `295`** after adding `start_candle_utc` to `_pat_id`).
- `failure_reasons`: `{}`

---

## 3. Unified Signal Engine Sync (`GET /api/v1/opportunities/unified-signals?limit=20`)

All 8 signals reference exact `instrument`, `provider`, `timeframe`, and lifecycle state (zero forced or live orders):

| Instrument | Provider | TF | Direction | Lifecycle State | Strategy |
|---|---|---|---|---|---|
| `EURUSD` | `biquote_market_data` | `H1` | `SELL` | `REJECTED` | `MULTI_TIMEFRAME_CONFLUENCE_ANALYTICAL` |
| `GBPUSD` | `biquote_market_data` | `H1` | `SELL` | `REJECTED` | `MULTI_TIMEFRAME_CONFLUENCE_ANALYTICAL` |
| `BTCUSDT` | `binance_spot_public` | `H1` | `WAIT` | `WAITING_FOR_CONFIRMATION` | `MULTI_TIMEFRAME_CONFLUENCE_ANALYTICAL` |
| `SOLUSDT` | `binance_spot_public` | `H1` | `WAIT` | `WAITING_FOR_CONFIRMATION` | `MULTI_TIMEFRAME_CONFLUENCE_ANALYTICAL` |
| `USDJPY` | `biquote_market_data` | `H1` | `WAIT` | `WAITING_FOR_CONFIRMATION` | `MULTI_TIMEFRAME_CONFLUENCE_ANALYTICAL` |
| `ETHUSDT` | `binance_spot_public` | `H1` | `WAIT` | `WAITING_FOR_CONFIRMATION` | `MULTI_TIMEFRAME_CONFLUENCE_ANALYTICAL` |
| `BNBUSDT` | `binance_spot_public` | `H1` | `WAIT` | `WAITING_FOR_CONFIRMATION` | `MULTI_TIMEFRAME_CONFLUENCE_ANALYTICAL` |
| `XAUUSD` | `biquote_market_data` | `H1` | `WAIT` | `WAITING_FOR_CONFIRMATION` | `VOL_EXPANSION_BREAKOUT` |

Note: `demo_approved_count = 0`; `MT5_LIVE` remains permanently disabled.

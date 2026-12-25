# Historical and Live Candle Verification Report

**Date:** 2026-12-20 (Sunday — Forex & MT5 metals weekend close)  
**Backend:** `http://127.0.0.1:8000` (`MT5: connected`, `DEMO` mode)

---

## 1. Representative Analysis Pipeline Matrix (`/api/v1/analysis/*`, `/api/v1/smc/*`, `/api/v1/order-flow/*`)

| Symbol | Requested Provider | TF | HTTP | Resolved Provider | Data State | Bars | Volume Type | Latest Candle UTC | Indicators | SMC Zones | Order Flow Provenance |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `1INCHUSDT` | `binance_spot_public` | `M15` | `200` | `binance_spot_public` | `HISTORICAL_DATA_READY` | `200` | `EXCHANGE_BASE` | `2026-12-20T10:45:00+00:00` | `10` | `48` | `ESTIMATED_TICK_FLOW` |
| `1INCHUSDT` | `AUTO` (omitted) | `M15` | `200` | `binance_spot_public` | `HISTORICAL_DATA_READY` | `200` | `EXCHANGE_BASE` | `2026-12-20T10:45:00+00:00` | `10` | `48` | `ESTIMATED_TICK_FLOW` |
| `BTCUSDT` | `binance_spot_public` | `M15` | `200` | `binance_spot_public` | `HISTORICAL_DATA_READY` | `200` | `EXCHANGE_BASE` | `2026-12-20T10:45:00+00:00` | `10` | `60` | `ESTIMATED_TICK_FLOW` |
| `ETHUSDT` | `binance_spot_public` | `H1` | `200` | `binance_spot_public` | `HISTORICAL_DATA_READY` | `200` | `EXCHANGE_BASE` | `2026-12-20T10:00:00+00:00` | `10` | `56` | `ESTIMATED_TICK_FLOW` |
| `BTCUSDT` | `binance_futures_public` | `H1` | `200` | `binance_futures_public` | `HISTORICAL_DATA_READY` | `200` | `EXCHANGE_FUTURES_CONTRACTS` | `2026-12-20T10:00:00+00:00` | `10` | `72` | `ESTIMATED_TICK_FLOW` |
| `EURUSD` | `biquote_market_data` | `H1` | `200` | `biquote_market_data` | `MARKET_CLOSED` | `169` | `TICK_VOLUME` | `2026-12-18T21:00:00+00:00` | `10` | `54` | `ESTIMATED_TICK_FLOW` |
| `GBPUSD` | `biquote_market_data` | `H1` | `200` | `biquote_market_data` | `MARKET_CLOSED` | `169` | `TICK_VOLUME` | `2026-12-18T21:00:00+00:00` | `10` | `58` | `ESTIMATED_TICK_FLOW` |
| `EURUSD` | `mt5_broker_terminal` | `H1` | `200` | `mt5_broker_terminal` | `MARKET_CLOSED` | `200` | `TICK_VOLUME` | `2026-12-18T23:00:00+00:00` | `10` | `54` | `ESTIMATED_TICK_FLOW` |
| `XAUUSD` | `mt5_broker_terminal` | `H1` | `200` | `mt5_broker_terminal` | `MARKET_CLOSED` | `200` | `TICK_VOLUME` | `2026-12-18T22:00:00+00:00` | `10` | `79` | `ESTIMATED_TICK_FLOW` |

---

## 2. Live Latest Normalized Candle Samples

- **`BTCUSDT` (`binance_spot_public`, `M15`):** `2026-12-20T10:45:00Z` | O=`46399.59` H=`46428.89` L=`46376.68` C=`46399.99` | `tick_volume=0`, `real_volume=32`
- **`1INCHUSDT` (`binance_spot_public`, `M15`):** `2026-12-20T10:45:00Z` | O=`0.0499` H=`0.0499` L=`0.0499` C=`0.0499` | `tick_volume=0`, `real_volume=0`
- **`ETHUSDT` (`binance_spot_public`, `H1`):** `2026-12-20T10:00:00Z` | O=`1549.88` H=`1552.58` L=`1546.19` C=`1550.01` | `tick_volume=0`, `real_volume=4650`
- **`BTCUSDT` (`binance_futures_public`, `H1`):** `2026-12-20T10:00:00Z` | O=`46449.9` H=`46462.9` L=`46229.8` C=`46377.1` | `tick_volume=0`, `real_volume=4392`
- **`EURUSD` (`biquote_market_data`, `H1`):** `2026-12-18T21:00:00Z` | O=`1.06657` H=`1.06706` L=`1.066465` C=`1.06669` | `tick_volume=1393`, `real_volume=null`
- **`XAUUSD` (`mt5_broker_terminal`, `H1`):** `2026-12-18T22:00:00Z` | O=`3654.68` H=`3657.43` L=`3646.97` C=`3647.33` | `tick_volume=5744`, `real_volume=null`, `spread=23`, `data_source="MT5"`

---

## 3. All-Timeframe Matrix (`1INCHUSDT`, `binance_spot_public`)

| Timeframe | HTTP | Data State | Count | Latest Candle UTC |
|---|---|---|---|---|
| `M1` | `200` | `HISTORICAL_DATA_READY` | `20` | `2026-12-20T10:50:00+00:00` |
| `M5` | `200` | `HISTORICAL_DATA_READY` | `20` | `2026-12-20T10:50:00+00:00` |
| `M15` | `200` | `HISTORICAL_DATA_READY` | `20` | `2026-12-20T10:45:00+00:00` |
| `M30` | `200` | `HISTORICAL_DATA_READY` | `20` | `2026-12-20T10:30:00+00:00` |
| `H1` | `200` | `HISTORICAL_DATA_READY` | `20` | `2026-12-20T10:00:00+00:00` |
| `H4` | `200` | `HISTORICAL_DATA_READY` | `20` | `2026-12-20T08:00:00+00:00` |
| `D1` | `200` | `HISTORICAL_DATA_READY` | `20` | `2026-12-20T00:00:00+00:00` |
| `W1` | `200` | `HISTORICAL_DATA_READY` | `20` | `2026-12-14T00:00:00+00:00` |

Note: `biquote_market_data` supports `M1, M5, M15, M30, H1, H4, D1`; requesting `W1` explicitly returns HTTP `422` (`SYMBOL_UNSUPPORTED`).

---

## 4. Instrument-Specific WebSocket & REST Fallback Verification

- **Binance Spot WS upstream:** `binance_spot_status: "CONNECTED"`, `612` symbols streaming, last message `2026-12-20T10:50:27.451350+00:00`.
- **`ws://127.0.0.1:8000/ws/market-data?symbols=BTCUSDT,1INCHUSDT&provider=binance_spot_public`:**
  - Frame 1: `{"type": "subscribed", "provider": "binance_spot_public", "transport": "WS", "upstream_ws_status": "CONNECTED", "symbols": ["1INCHUSDT", "BTCUSDT"]}`
  - Frame 2: `{"type": "tick", "provider": "binance_spot_public", "transport": "WS", "symbol": "BTCUSDT", "bid": 46384.45, "ask": 46384.45, "last": 46384.45, "volume": 11837.03297, "timestamp_utc": "2026-12-20T10:50:15.016000+00:00", "event_time_ms": 1797763815016}`
  - Frame 3: `event_time_ms: 1797763816016` (advancing timestamp; duplicate frames suppressed)
- **`ws://127.0.0.1:8000/ws/market-data?symbols=1INCHUSDT&provider=binance_spot_public`:**
  - Frame 1: `subscribed` (`transport: "WS"`, `upstream_ws_status: "CONNECTED"`)
  - Frame 2: `{"type":"tick","provider":"binance_spot_public","transport":"WS","symbol":"1INCHUSDT","bid":0.0499,"ask":0.0499,"last":0.0499,"volume":1574638.6,"timestamp_utc":"2026-12-20T10:50:26.244000+00:00","event_time_ms":1797763826244}`
- **`ws://127.0.0.1:8000/ws/market-data?symbols=BTCUSDT&provider=binance_futures_public`:**
  - Frame 1: `{"type":"subscribed","provider":"binance_futures_public","transport":"REST_FALLBACK","upstream_ws_status":"REST_FALLBACK","symbols":["BTCUSDT"]}` (`fstream.binance.com` WS times out in this network; frontend falls back cleanly to 5s REST polling).
- **`ws://127.0.0.1:8000/ws/market-data?symbols=XAUUSD&provider=mt5_broker_terminal`:**
  - Frame 1: `{"type":"subscribed","provider":"mt5_broker_terminal","transport":"WS","symbols":["XAUUSD"]}`

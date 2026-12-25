# Complete Interactive Chart Engine Report

**Date:** 2026-12-20  
**Files Modified:** `backend/app/api/market_routes.py`, `frontend/src/app/trading/page.tsx`  
**Chart Engine Reused:** `frontend/src/components/charts/MT5TerminalChart.tsx` (`lightweight-charts`)

---

## 1. Multi-Provider Candle & Tick Routing Implemented

- `GET /api/v1/market/candles/{symbol}` and `GET /api/v1/market/tick/{symbol}` now accept optional `provider` and `market` query parameters and auto-resolve external venues when MT5 lacks the symbol (e.g. `BTCUSDT`).
- Enforces ascending chronological ordering, duplicate timestamp removal, missing-interval gap detection (**zero synthetic candles filled**), explicit `volume_type` (`EXCHANGE_BASE`, `EXCHANGE_FUTURES_CONTRACTS`, `TICK_VOLUME`), `data_state` (`LIVE`, `HISTORICAL`, `MARKET_CLOSED`, `STALE`, `DATA_UNAVAILABLE`), `latest_timestamp_utc`, and `execution_eligible`.
- Trading Workspace displays provider/state/bar-count/volume-type/latest-bar metadata, `DATA_ONLY` badge for external feeds, **`Patterns: ON/OFF`** overlay toggle alongside `SMC/S&R`, and keeps existing `lightweight-charts` features (candlestick/OHLC/line/Heikin Ashi, 20 timeframes, zoom/pan/crosshair, SMA/EMA/BB/VWAP/Volume/RSI/MACD/ATR/Stoch, horizontal lines).

---

## 2. Live Verification Across 6 Representative Instruments (`2026-12-20T10:32Z`)

| Symbol | Provider | TF | Bars | Volume Type | Gaps | Tick State | Bid | Exec Eligible |
|---|---|---|---:|---|---:|---|---:|---|
| `BTCUSDT` | `binance_spot_public` | `H1` | `120` | `EXCHANGE_BASE` | `0` | `LIVE` | `46373.9` | `False` |
| `BTCUSDT` | `binance_spot_public` | `M15` | `120` | `EXCHANGE_BASE` | `0` | `LIVE` | `46373.9` | `False` |
| `BTCUSDT` | `binance_futures_public` | `H1` | `120` | `EXCHANGE_FUTURES_CONTRACTS` | `0` | `LIVE` | `46350.4` | `False` |
| `ETHUSDT` | `binance_spot_public` | `H1` | `120` | `EXCHANGE_BASE` | `0` | `LIVE` | `1551.71` | `False` |
| `EURUSD` | `biquote_market_data` | `H1` | `121` | `TICK_VOLUME` | `1` | `MARKET_CLOSED` | `1.06664` | `False` |
| `GBPUSD` | `biquote_market_data` | `H1` | `121` | `TICK_VOLUME` | `1` | `MARKET_CLOSED` | `1.27697` | `False` |
| `XAUUSD` | `mt5_broker_terminal` | `H1` | `120` | `TICK_VOLUME` | `5` | `STALE` | `3647.33` | `True` |

---

## 3. Limitations

- Historical pagination (`start_pos > 0`) uses MT5 IPC directly; external REST endpoints fetch the newest `count` window (`<= 1000` Spot, `<= 1500` Futures, `<= 500` biquote).
- Live WebSocket ticks stream MT5 symbols via `/ws/market-data` and Binance Spot via `data-stream.binance.vision`; Binance Futures uses REST fallback.
- Interactive multi-point drawing tools beyond horizontal lines (trendline/rectangle/Fib drag tools) remain limited to the existing `MT5TerminalChart` horizontal-line & overlay capabilities.

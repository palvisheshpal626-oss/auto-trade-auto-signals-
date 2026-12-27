# MASTER CRYPTO F&O STAGE B ACTIVATION REPORT

**Date (UTC):** `2026-12-27T04:41:00+00:00`
**Branch:** `fix/cf-signal-clarity-and-performance`
**Baseline Commit:** `fffcb72`

## 1. Live 6-Exchange OHLCV & Causal Stage B Features (`multi-exch-ohlcv-v1.0.0`)

Persisted **`601` real venue-isolated H1 OHLCV candles** into SQLite `cf_multi_exchange_candles` in **`3,445.9 ms`** (`6/6 OK`, zero cross-exchange substitution):

| Exchange | Native Symbol | Candles | Last Close | `EMA20` | `EMA50` | `RSI14` | `ATR14` | `RVOL20` | Outlook | Latency |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `BITGET` | `BTCUSDT` | `100` | `49,245.0` | `49,300.05` | `49,205.79` | `47.39` | `239.60` | `0.567` | `WAIT` | `2.80 s` |
| `BYBIT` | `BTCUSDT` | `100` | `49,247.1` | `49,303.18` | `49,209.41` | `47.47` | `241.41` | `0.371` | `WAIT` | `2.72 s` |
| `GATEIO` | `BTC_USDT` | `100` | `49,251.4` | `49,304.13` | `49,209.49` | `47.58` | `237.27` | `0.466` | `WAIT` | `3.21 s` |
| `HYPERLIQUID` | `BTC-USD` | `101` | `49,246.0` | `49,307.03` | `49,219.40` | `47.05` | `231.29` | `0.460` | `WAIT` | `2.72 s` |
| `KUCOIN` | `XBTUSDTM` | `100` | `49,258.7` | `49,319.11` | `49,228.36` | `47.31` | `233.99` | `0.220` | `WAIT` | `2.74 s` |
| `MEXC` | `BTC_USDT` | `100` | `49,248.0` | `49,303.81` | `49,209.73` | `47.21` | `233.98` | `0.578` | `WAIT` | `3.38 s` |

## 2. RTX 3050 GPU vs CPU Verification (`gpu_check.py`)

| Component | Device / Version | Measured Result | Engineering Decision |
| --- | --- | --- | --- |
| GPU Hardware | `NVIDIA GeForce RTX 3050 6GB Laptop GPU` | `6,144 MiB` total / `6,001 MiB` free / Driver `610.91` | Healthy |
| `xgboost` (`20,000 × 16`, 100 trees, depth 6) | `3.4.1` CPU (`hist`) | **`312.0 ms`** (`acc = 1.0000`) | **Keep CPU default** for `<100k` rows |
| `xgboost` (`20,000 × 16`, 100 trees, depth 6) | `3.4.1` CUDA (`cuda:0`) | **`447.0 ms`** (`acc = 1.0000`, `0.70×`) | Host→GPU transfer outweighs gain at 20k rows |
| `torch` | `2.15.0+cpu` | `cuda_available = False` | CPU wheel installed |

## 3. Immutable Safety Locks
`shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false` | **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`WAIT`**

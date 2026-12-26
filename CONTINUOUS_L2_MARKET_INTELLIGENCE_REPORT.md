# Continuous L2 Market Intelligence Report

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `d612fff`
**Collector:** `scripts/shadow_l2_collector.py` (`Binance USD-M @depth@100ms` + REST `/fapi/v1/depth?limit=100`)

## 1. Event Reconciliation (`634` Received vs `576` Persisted)

- **Initial live capture (`22.38 s`, `L2_RC=0`):** `634` raw `@depth@100ms` events received, **`576` synchronized L2 rows persisted** across **`3` Zstd Parquet files** under `data/archives/l2_depth/`.
- **Difference (`58` events):** Pre-synchronization buffered updates with `u < lastUpdateId` dropped per official Binance USD-M Futures snapshot synchronization specification. **Zero lost post-sync events** (`gap_count = 0` on all `5/5` symbols).

## 2. Per-Symbol Synchronized L2 Summary

| Symbol | Persisted Rows | Avg Spread (bps) | Avg `imb_l5` | Avg `imb_l20` | Total Sequence Gaps |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `BTCUSDT` | `129` | `0.0203` | `+0.0465` | `+0.1056` | `0` |
| `ETHUSDT` | `124` | `0.0635` | `-0.1229` | `-0.0626` | `0` |
| `SOLUSDT` | `113` | `1.6646` | `+0.0335` | `+0.1468` | `0` |
| `XRPUSDT` | `111` | `1.2434` | `+0.0645` | `+0.2109` | `0` |
| `BNBUSDT` | `99` | `0.2144` | `-0.6041` | `-0.2529` | `0` |
| **Total** | **`576`** | — | — | — | **`0`** |

*Note:* All rows carry `is_synchronized_l2=True` and exchange/receipt timestamps. `15m`, `1h`, `6h`, `24h`, and `7d` continuous L2 collection checkpoints remain **`PENDING_REAL_ELAPSED_TIME`** (22.38 s collected so far).

## 3. Microstructure Features & Causal Limits

- Implemented causal features: best bid/ask, spread (abs & bps), top-5 & top-20 order-book imbalance, top-20 bid/ask volume, sequence-ID tracking (`U`/`u`/`pu`), and gap/resync counters.
- Not claimed from short top-20 summaries: spoofing, institutional intent, or multi-day historical L2 depth reconstruction.

## 4. Safety & Library Notes

- Native Binance USD-M WebSocket feed (`shadow_ws_monitor.py`) preserved: **`357,161 / 357,161` events persisted (100%)**, `reconnect_count=9` (auto-recovered).
- `Cryptofeed 2.4.1` remains **`BLOCKED_EXTERNAL_DEPENDENCY`** (`order-book==0.6.1` requires Microsoft Visual C++ 14.0+ Build Tools).
- `HftBacktest 2.4.4` verified on the real `BTCUSDT` L2 Parquet archive (`258` `event_dtype` events, `mean_spread_bps=0.0203`, `HFT_TEST_RC=0`).

# Continuous WebSocket Integrity Report

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Snapshot captured:** `2026-12-26T12:37:05.750123+00:00`
- **Status:** **`PARTIAL_PASS`** (zero dropped/duplicate/gap events across `32` live snapshots; persistent `run_ws_persistent()` verified separately; 15m/1h continuous checkpoints pending elapsed time).

## Cumulative Archive & Stream Integrity (`shadow_ws_status`)

| Metric | Measured Total |
|---|---:|
| Snapshots recorded | **`32`** |
| `sum_raw_events` | **`143,615`** |
| `sum_parsed_events` | **`137,474`** |
| `sum_persisted_events` | **`137,474`** (`100%` of parsed events) |
| `sum_dropped_events` | **`0`** |
| `sum_duplicate_events` | **`0`** |
| `sum_sequence_gaps` | **`0`** |
| Parquet archive files / size | **`138` files / `2.20 MB`** (Zstd) |

Note: the `6,141` gap between `sum_raw` (`143,615`) and `sum_parsed` (`137,474`) is strictly historical row `id=2` recorded before the `parsed_events`/`persisted_events` columns were added. Every snapshot since has `raw == parsed == persisted`.

## Latest 5 Live Snapshots (`PID=17108`)

| ID | Raw | Parsed | Persisted | `bookTicker` | `trade` | `aggTrade` | Gaps | ETH Bid/Ask | Recorded UTC |
|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `32` | `8821` | `8821` | `8821` | `8106` | `715` | `0` | `0` | `1571.68 / 1571.69` | `12:36:49.875Z` |
| `31` | `4802` | `4802` | `4802` | `4315` | `487` | `0` | `0` | `1572.49 / 1572.50` | `12:36:23.827Z` |
| `30` | `2793` | `2793` | `2793` | `2560` | `233` | `0` | `0` | `1572.71 / 1572.72` | `12:36:01.246Z` |
| `29` | `5148` | `5148` | `5148` | `4814` | `334` | `0` | `0` | `1572.71 / 1572.72` | `12:35:35.333Z` |
| `28` | `8440` | `8440` | `8440` | `7946` | `494` | `0` | `0` | `1572.71 / 1572.72` | `12:35:12.081Z` |

## Persistent Single-Connection Verification (`run_ws_persistent`)

- Flush 1: `uptime=4.01s`, `reconnect_count=0`, `max_gap_sec=0.218`, `514/514` persisted (`trade=22`).
- Flush 2: `uptime=10.0s`, `reconnect_count=0`, `max_gap_sec=2.754`, `1570/1570` persisted (`trade=80`).
- Stream limitation: `@aggTrade` and `@markPrice@1s` emit `0` frames on `wss://fstream.binance.com`; monitor uses live `@bookTicker` + `@trade` + REST `/fapi/v1/premiumIndex`.

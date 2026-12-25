# PHASE 01 — PERFORMANCE BENCHMARK

Measured directly on live host (`2026-12-25T03:58:18Z`):

- **CPU:** `9.6%` | **RAM:** `11.37 / 15.23 GB` (`74.6%`) | **Disk `E:` free:** `4.62 GB / 97.65 GB`.
- **Last 3 Live Scanner Cycles (`10` symbols each):**
  - `cf-55816cde3d`: **`27,234.1 ms`** (`2.72s`/sym)
  - `cf-8524698967`: **`27,552.6 ms`** (`2.76s`/sym)
  - `cf-51c61d1333`: **`43,910.4 ms`** (`4.39s`/sym)
- **Rolling Average Symbol Duration (`coverage` API):** `5,346.0 ms/symbol`.
- **Estimated Full-Sweep Time (`487` remaining):** `2,603.5s` (`~43.4 min` continuous processing).
- **API Payload Bottlenecks Identified:**
  - `GET /api/v1/crypto-futures/opportunity-view?include_history=true&limit_signals=500` → **`5,051,800` B (`5.05 MB`)**
  - `GET /api/v1/crypto-futures/overview` → **`736,668` B (`737 KB`)**
  - `GET /api/v1/crypto-futures/coverage` → `1,369` B | `conflicts` → `81` B
- **Frontend Production Build (`next build`):** `exit 0`, `27/27` routes compiled in `13.9s`, `/crypto-futures` `13.4 kB`.

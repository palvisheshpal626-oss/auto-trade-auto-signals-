# MASTER FORWARD PERFORMANCE REPORT

**Generated:** 2026-12-23 UTC  
**Execution Mode:** `SHADOW_ONLY` (zero real/DEMO orders placed)

## 1. Continuous Background Worker Proof

Live SQLite `cf_signals` row count grew organically during this session without manual intervention:
- Baseline snapshot (Phase 20.2.3): `1,087`
- Master Directive start: `1,212`
- Master Directive post-settlement check: **`1,232`**

Stage A universe breadth remains **`517 / 517` (`100.00%`)** persisted in `cf_universe_screen`, and live HTTP endpoint `GET /api/v1/crypto-futures/universe-screen?limit=5` returned **`HTTP 200` (`3,310` bytes)**.

## 2. Complete Forward Signal Economic Picture

- **Original TP2/SL-only resolved (`n=25`):** `7W/18L`, `28.00%` WR, `-0.2485R` exp, `PF 0.694`, `total -6.2115R`, `maxDD 15.6922R`.
- **Settled expired directional (`n=190`, `1.0x` cost):** `76W/114L`, `40.00%` WR, `-0.1554R` exp, `PF 0.708`, `total -29.5269R`, `maxDD 38.4130R`.
- **Combined full economic (`n=215`):** `83W/132L`, `38.60%` WR, **`-0.1662R`** exp, `PF 0.706`, **`total -35.7384R`**, `maxDD 48.3609R`.
- **Top emerging forward candidate:** `CF_ORDERFLOW_CONFIRMATION` (`n=18`, `50.00%` WR, `+0.2740R` exp, `PF 1.878`, `total +4.9317R`) — below 30-cluster / 60-promotion floor; continue `SHADOW_ONLY` observation.

## 3. Adaptive TTL Upgrade Live Readiness

`compute_adaptive_ttl_hours()` is integrated into [signal_store.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/signal_store.py) and [engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/engine.py) (`M15: 8–12h`, `H1: 24–48h`, `H4: 72–120h`, `D1: 240–336h`). A backend reload will activate the new TTL on subsequent worker cycles.

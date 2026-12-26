# Continuous Worker Activation & Prospective Validation Deadlock Recovery

**Branch:** `fix/cf-signal-clarity-and-performance` (baseline `fd91368`)  
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Level C Manual Signal Status:** **`MANUAL_SIGNAL_NOT_READY`** | **`NO_VALIDATED_CHAMPION`** | **`NO_VALIDATED_ECONOMIC_EDGE`** | Signal: **`WAIT`**

## 1. Live Continuous Worker — **ACTUALLY RUNNING**

- **Active OS PID:** **`1664`** (`python.exe`, started `2026-12-26 12:14:31` local / `06:44:34Z` UTC)
- **Command Line:** `backend\.venv\Scripts\python.exe scripts\shadow_live_worker.py --interval-sec 300`
- **Lockfile:** `data/shadow_live_worker.pid` (`1664`) — duplicate worker launch verified blocked
- **Log File:** `data/logs/shadow_live_worker.log`
- **Latest Heartbeat:** `heartbeat_id = 7`, `cycle = 7`, `status = ALIVE_CONTINUOUS`, `recorded_at_utc = 2026-12-26T06:44:37.497003+00:00`
- **Total Persisted Heartbeats in SQLite:** `7` (continuing from prior restarts `5760` → `1516` → `1664`)

## 2. Prospective Validation Deadlock — **CONFIRMED & REPAIRED**

- **Root Cause Found:** In `fd91368`, `scripts/shadow_live_worker.py` unconditionally called `pos.transition("RESEARCH_QUALIFICATION"); pos.transition("NOT_TRIGGERED")` for every candidate because Level C manual certification was unavailable. That prematurely terminated valid Level B exploratory paper entries before they could enter `ENTRY_PENDING`.
- **Exact Repair Implemented (`scripts/shadow_live_worker.py`):**
  - **Level A (Exploratory SHADOW prediction):** Unchanged; records causal closed-candle predictions independently into `shadow_live_predictions`.
  - **Level B (Exploratory paper-trading qualification):** Persists genuine qualified research candidates into new SQLite table `shadow_paper_positions` (`qualification_level='LEVEL_B_EXPLORATORY_PAPER'`, `manual_signal_status='MANUAL_SIGNAL_NOT_READY'`, `broker_pnl_delta=0.0`).
    - When `direction` is `LONG_CANDIDATE`/`SHORT_CANDIDATE` and cost-inclusive `net RR >= 1.80` (`(0.04 - 0.001)/(0.02 + 0.001) = 1.8571`), transitions cleanly to **`ENTRY_PENDING`**.
    - When `direction` is `NEUTRAL` (below frozen DEV `q80` threshold), returns **`RESEARCH_REJECTED`** (no longer mislabeled `NOT_TRIGGERED`).
  - **Level C (Certified manual signal):** Strictly preserved as **`WAIT`** / **`MANUAL_SIGNAL_NOT_READY`**.

## 3. Live Database State Verified

- **Unique Predictions (`shadow_live_predictions`):** `6` (`PENDING_MATURITY`, deduplication verified `new_predictions = 0` on repeated H1 candle).
- **Level B Exploratory Paper Entries (`shadow_paper_positions`):** **`3` `ENTRY_PENDING`** (`broker_pnl_delta = 0.0`):
  - `C01` (`ETHUSDT` `LONG`): entry `1560.08`, SL `1528.8784`, TP1 `1622.4832`, net RR `1.8571`, **`ENTRY_PENDING`** (`MANUAL_SIGNAL_NOT_READY`)
  - `C02` (`ETHUSDT` `LONG`): entry `1560.08`, SL `1528.8784`, TP1 `1622.4832`, net RR `1.8571`, **`ENTRY_PENDING`** (`MANUAL_SIGNAL_NOT_READY`)
  - `C05` (`ETHUSDT` `LONG`): entry `1560.08`, SL `1528.8784`, TP1 `1622.4832`, net RR `1.8571`, **`ENTRY_PENDING`** (`MANUAL_SIGNAL_NOT_READY`)
  - `C06` (`LogReg`): **`RESEARCH_REJECTED`** (below frozen DEV `q80` threshold `0.51953`)
- **Microstructure Zstd Parquet Archive (`data/microstructure_archive/`):** **`6` live Parquet files** (`BTCUSDT` & `ETHUSDT` L2 depth + executed `aggTrades`, growing automatically every 300s cycle).
- **Threshold Registry (`shadow_threshold_registry`):** `24` rows preserved (`C01 top1_q99=0.675326`, `C02 top1_q99=0.790544`, `C06 top30_q70=0.514958`).
- **Virtual Accounts (`shadow_virtual_accounts`):** `7` isolated accounts (`10–1,000 USDT`, `broker_pnl_delta = 0.0`).

## 4. Remaining Honest Blockers

- Genuine elapsed market time required for H1 (`24h`) and D1 (`7d`) prediction maturation (`30/60/100/250/500/1000` independent outcomes).
- Fast-frequency (WebSocket/1s) SL/TP monitor for `ENTRY_PENDING` / `POSITION_OPEN` positions, isolated `uv`/Python `3.11.17` venvs for `Qlib`/`RD-Agent`/`PySR`, Electron live UI binding, independent human review, and India legal/venue review remain open.

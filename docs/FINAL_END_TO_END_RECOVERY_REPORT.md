# Final End-to-End Live Paper Execution & Recovery Report

**Baseline Commit:** `127c73d` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Final Verdict:** **`MANUAL_SIGNAL_NOT_READY`** | **`NO_VALIDATED_CHAMPION`** | **`NO_VALIDATED_ECONOMIC_EDGE`** | Signal: **`WAIT`**

## 1. Threshold Registry Discrepancy Resolved (`shadow_threshold_registry`)

- Earlier summary prose mistakenly cited `0.790...` for CatBoost; the actual runtime JSON and SQLite registry confirm:
  - **`C01_CatBoost` `top1_q99` = `0.675326`** (`0.790544` belongs to **`C02_LightGBM`**).
  - **`C06_LogReg` `top30_q70` = `0.514958`** recovered cleanly.
- All **24** exact `(campaign_id, percentile, frozen_threshold, artifact_sha256)` rows are now persisted in SQLite `shadow_threshold_registry` and read directly at runtime by `scripts/shadow_live_worker.py`.

## 2. Live Production Worker Verification (`scripts/shadow_live_worker.py --once`)

- **PID Executed:** `1516` (`heartbeat_id = 6`, `cycle = 6`, `status = ALIVE_READ_ONLY`)
- **Saved Models Reloaded From Disk (`data/models/shadow_v1/`):** `CatBoost`, `LightGBM`, `XGBoost`, `LogReg`
- **`PaperPositionLifecycle` Wired Live:** Each candidate transitions `PREDICTION -> RESEARCH_QUALIFICATION -> NOT_TRIGGERED` (`broker_pnl_delta = 0.0`, zero fabricated fills while manual signals are unvalidated).
- **Idempotency Verified:** `new_predictions = 0` on the same closed `ETHUSDT H1` candle (zero duplicates).
- **Compressed Parquet Microstructure Archive Started (`data/microstructure_archive/`):**
  - `ETHUSDT_l2_20261226T064019Z.parquet` (**100** bid/ask rows, Zstd)
  - `ETHUSDT_aggtrades_20261226T064019Z.parquet` (**100** executed trades, Zstd)
- **Background Daemon Note:** Single-shot execution verified (`--once`). Continuous `--interval-sec 300` loop is ready to run whenever the host workstation stays awake.

## 3. Honest Section 21 Requirement Classifications

| Requirement | Classification | Evidence |
| --- | --- | --- |
| Exact `Decimal` sizing (`BTCUSDT` & `XLMUSDT` fixtures) | `FULLY_FUNCTIONAL` | `final_edge_validation.py` + `test_final_edge_validation.py` |
| Saved ML models (`CatBoost`, `LightGBM`, `XGBoost`, `LogReg`) live inference | `FULLY_FUNCTIONAL` | `data/models/shadow_v1/*` reloaded by `shadow_live_worker.py` |
| SQLite `shadow_threshold_registry` (24 rows) | `FULLY_FUNCTIONAL` | Populated & read live at runtime (`C01 q99=0.675326`, `C06 q70=0.514958`) |
| `PaperPositionLifecycle` wired to worker | `FULLY_FUNCTIONAL` | Executed live (`cycle=6`, `NOT_TRIGGERED`, `broker_pnl_delta=0.0`) |
| 2-process OS restart recovery | `FULLY_FUNCTIONAL` | `proc1_pid=15428` → `proc2_pid=5760`, 0 duplicates |
| Compressed L2 & `aggTrades` Parquet archive | `FULLY_FUNCTIONAL` | 2 live Zstd Parquet snapshots captured (`ETHUSDT`) |
| Read-only dashboard APIs (`/api/v1/shadow-live/*`) | `FULLY_FUNCTIONAL` | Backed directly by `trading_system.db` |
| Frontend/Electron UI wired live to `/api/v1/shadow-live/*` | `PARTIALLY_INTEGRATED` | Backend API ready; Electron operator verification pending |
| `cryptofeed 3.0.5`, `nautilus_trader 1.231.0`, `hftbacktest 2.4.4` | `PARTIALLY_INTEGRATED` | Installed & import-verified; full L2 replay awaits archive depth |
| `Qlib`, `RD-Agent`, `PySR`, `FinceptTerminal` | `BLOCKED_WITH_VERIFIED_ERROR` | Python 3.13 / LLM key / license constraints documented |
| `pip check` pin conflicts (`numpy 2.2.6` vs `vectorbt`; `ccxt` vs `htmldate`/`trafilatura`) | `BLOCKED_WITH_VERIFIED_ERROR` | Upstream pins incompatible inside single venv |
| Multi-regime prospective outcomes (`30/60/100/250/500/1000`) | `PENDING_MARKET_DATA` | 6 live predictions `PENDING_MATURITY`, elapsed `< 15 min` |
| Economic probability calibration (`calibrated_probability`) | `PENDING_MARKET_DATA` | Retained `null` until prospective calibration matures |
| Independent human review & India legal/venue review | `NOT_IMPLEMENTED` | External operator/counsel action required |

## 4. Regression Tests
- All **39** deterministic pytest suites passed (`197 passed in 3.18s`).

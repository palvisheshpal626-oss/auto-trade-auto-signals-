# FINAL REMEDIATION AND REVALIDATION REPORT — AI AUTONOMOUS TRADING TERMINAL

**Date:** 2026-12-19 (Saturday — Forex Markets Closed)  
**Project Path:** `E:\AI tool for tr`  
**Baseline Report:** `FINAL_MASTER_AUDIT_REPORT_2026_12_19.md`  
**Execution Mode:** `MT5_DEMO` (`allow_live_execution: false`, Broker: `MetaQuotes-Demo`, Login: `5060453829`)

---

## 1. Original Audit Findings Recap

1. **Oversized Lot Losses (`-$2,716.29`):** Three `m19_trades` (`GBPCHF` `14.67` lots, `AUDUSD` `13.11` lots, `EURCAD` `12.98` lots) accounted for `-$2,708.01` (`99.7%`) of total live DEMO losses.
2. **Failed Walk-Forward Validations:** All 4 historical `quant_cv_validations` runs failed (`OOS PF 0.18–0.83`, negative expectancy).
3. **Zero Resolved `80%+` Calibration Observations:** Hunter `80–100%` bands showed `0` observations (`INSUFFICIENT_DATA`).
4. **839 Pending M21 Shadow Outcomes:** `839` of `1,055` rows in `m21_shadow_outcomes` remained `PENDING`.
5. **Test Suite DB Contamination:** `pytest` failed `3/10` tests because `tests/` wrote to and read from the shared live `data/sqlite/trading_system.db`.
6. **Infrastructure Gaps:** `DuckDB` had `0` tables, `Redis` timed out, `Supabase` service key was unset, Economic Calendar had `0` events, and `BTCUSD` was absent on `MetaQuotes-Demo`.

---

## 2. Priority 1 — Root Cause & Fix of Oversized Lot Losses

### 2.1 Forensic Trade Audit
| Trade ID | Order ID | Approval ID | Symbol / Dir | Entry → Exit | SL Dist | Equity | Assumed `tick_value` | Actual MT5 `tick_value_loss` | Approved / Exec Lots | Actual Broker P&L |
|---|---|---|---|---|---|---|---|---|---|---|
| `mtrd_6cdb46af3a` | `mord_6a7dc04e05d4` | `apv_7f25aec415c9` | `GBPCHF` BUY | `1.11421` → `1.11353` | `6.7` pips | `$98,299.48` | **`1.0`** | **`1.15036`** | `14.67` / `14.67` | **`-$1,144.96`** |
| `mtrd_0016a54ef3` | `mord_8408bacbd6ac` | `apv_f1044622a323` | `AUDUSD` SELL | `0.64099` → `0.64171` | `7.4` pips | `$97,046.81` | `1.0` | `1.0` | `13.11` / `13.11` | **`-$943.92`** |
| `mtrd_2ccff2ea4d` | `mord_7508ca0aae09` | `apv_3bf607819257` | `EURCAD` SELL | `1.54366` → `1.54435` | `7.7` pips | `$99,951.37` | **`1.0`** | **`0.69302`** | `12.98` / `12.98` | **`-$619.13`** |

### 2.2 Exact Code Defects Found & Fixed
1. **Field-Name Mismatch in `HistoricalDataManager.get_symbol_spec()` ([data_manager.py](file:///E:/AI%20tool%20for%20tr/backend/app/research/data_manager.py#L242-L295)):**
   - `NormalizedSymbol` defines `tick_value`, `tick_size`, and `contract_size`, whereas `get_symbol_spec()` queried `trade_tick_value`, `trade_tick_size`, and `trade_contract_size`, **silently falling back to `tick_value = 1.0` for every symbol** (understating `GBPCHF` risk by `15%`).
   - **Fix:** Read `trade_*` and normalized attributes (`tick_value`, `tick_size`, `contract_size`), query live `mt5.symbol_info(symbol)` when `tick_value <= 0`, and mark `cost_source = "BROKER_SPEC_MISSING_TICK_VALUE"` if still missing.
2. **Missing Input Validation in `DynamicPositionSizer.calculate()` ([rules.py](file:///E:/AI%20tool%20for%20tr/backend/app/risk/rules.py#L186-L270)):**
   - Added fail-closed guards rejecting `equity <= 0`, `entry_price <= 0`, `stop_loss <= 0`, zero/negative SL distance, `contract_size <= 0`, `tick_size <= 0`, `conversion_rate <= 0`, and `BROKER_SPEC` `tick_value <= 0` (`calculated_lots = 0.0`).
3. **Oversized Explicit Lot Rejection in M18 `R20` ([engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/risk/engine.py#L1096-L1122), [models.py](file:///E:/AI%20tool%20for%20tr/backend/app/risk/models.py#L211-L214)):**
   - Added `suggested_volume` to `RiskValidationRequest` and `R20_SUGGESTED_VOLUME_EXCEEDS_RISK` rejection when requested volume exceeds risk-compliant `calculated_lots * 1.02`.

---

## 3. Priority 2 — Strategy Walk-Forward Investigation & Governance

### 3.1 Original 4 Failed CV Runs + Live 1,000-Bar Re-Validation (`MT5_HISTORICAL_BARS`)
| Strategy | Symbol / TF | Dataset / Bars | OOS Trades | OOS Net Expectancy | OOS Profit Factor | Verdict |
|---|---|---|---|---|---|---|
| `TF_01` | `EURUSD H1` | Historical `quant_cv_validations` | 13 | `-5.93` | `0.56` | **FAIL** |
| `TF_01` | `EURUSD H1` | Historical `quant_cv_validations` (#2) | 17 | `-2.52` | `0.83` | **FAIL** |
| `TF_01` | `EURUSD H1` | Live 1,000-bar Purged CV | 17 | `-7.38` | `0.43` | **FAIL** |
| `BR_01` | `EURCAD M15` | Historical `quant_cv_validations` | 12 | `-8.43` | `0.18` | **FAIL** |
| `BR_01` | `EURUSD H1` | Live 1,000-bar Purged CV | 8 | `-6.36` | `0.57` | **FAIL** |
| `MR_01` | `USDCAD M15` | Historical `quant_cv_validations` | 10 | `-6.31` | `0.40` | **FAIL** |
| `MR_01` | `EURUSD H1` | Live 1,000-bar Purged CV | 10 | `+0.87` | `1.08` (`< 1.10`) | **FAIL** |
| `SC_01` | `EURUSD H1` | Live 1,000-bar Purged CV | 15 | `-8.38` | `0.49` | **FAIL** |
| `RV_01` | `EURUSD H1` | Live 1,000-bar Purged CV | 14 | `+7.84` | `2.00` | Single-window only |
| `RV_01` | `EURUSD M15` | Live 1,000-bar Purged CV | 10 | `-10.82` | `0.19` | **FAIL** |
| `RV_01` | `GBPUSD H1` | Live 1,000-bar Purged CV | 16 | `+0.63` | `1.05` (`< 1.10`) | **FAIL** |
| `RV_01` | `USDJPY H1` | Live 1,000-bar Purged CV | 39 | `-25.29` | `0.10` | **FAIL** |
| `RV_01` | `XAUUSD H1` | Live 1,000-bar Purged CV | 34 | `-29.15` | `0.05` | **FAIL** |

### 3.2 Governance Action Taken
Marked `TF_01`, `BR_01`, `MR_01`, `SC_01`, and `RV_01` as **SUSPENDED / RESEARCH-ONLY** in `quant_suspended_strategies` (`5` rows persisted; all historical data preserved; all `240` strategies in `strategy_validation_gate` remain `demo_eligible: false`).

---

## 4. Priorities 3 & 4 — AI Signal Calibration & M21 Shadow Resolution

1. **Calibration (`80%+` Bands):** `MetaLabelingEngine` enforces `ece <= 0.12 and brier < 0.25`. Currently `calibration_status` is `null` / `UNCALIBRATED` (`model_version: null`). The `8` `EURCHF` shadow rows with `calibrated_probability = 1.0` (`model_version: None`) are still `PENDING`, so `80%+` bands legitimately report `0` resolved observations (`INSUFFICIENT_DATA`). Threshold (`0.7` / `0.8`) left unchanged.
2. **M21 Pending Shadow Outcomes ([shadow_tracker.py](file:///E:/AI%20tool%20for%20tr/backend/app/learning/shadow_tracker.py#L115-L135)):**
   - **Defect Found:** `evaluate_pending_with_candles()` only fetched the newest `100` rows (`limit=100`), starving `739+` older `PENDING` rows, and used `self.sqlite.connect()` / undefined `ShadowRecord` in the new query path.
   - **Fix & Genuine Resolution:** Updated to query oldest `PENDING` records FIFO (`ORDER BY signal_timestamp_utc ASC`) over `250` real MT5 candles. Running against real Friday `M15` bars genuinely resolved **`54` records** (`+6` `WIN`, `+48` `LOSS`):
     - **Before:** `128 WIN`, `88 LOSS`, `839 PENDING` (`59.26%` resolved WR).
     - **After:** **`134 WIN`**, **`136 LOSS`**, **`785 PENDING`** (**`49.63%`** resolved WR). Remaining `785` stayed `PENDING` honestly (SL/TP not hit before weekend close).

---

## 5. Priority 5 — Isolated Test Environment & Regression Results

- Created [conftest.py](file:///E:/AI%20tool%20for%20tr/backend/tests/conftest.py) (`autouse=True`) isolating `SQLITE_PATH`, `DUCKDB_PATH`, `PARQUET_DIR` per test via `tmp_path` and disabling Redis (`REDIS_ENABLED=false`).
- Created [test_lot_sizing_and_risk_regression.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_lot_sizing_and_risk_regression.py) (`4` tests covering all 8 required regression cases).
- Fixed broker mock in [test_m19_execution.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_m19_execution.py#L48-L62) to include `trade_tick_size`, `trade_tick_value`, `trade_tick_value_loss`, and `trade_contract_size`.

### Re-Validation Test Results (Run After Final Edits)
- **Backend Isolated `pytest` (7 suites):** **`19 passed, 0 failed in 59.89s`**:
  - `tests/test_lot_sizing_and_risk_regression.py` (4 passed)
  - `tests/test_m18_risk_engine.py` (passed — previously failed on shared DB)
  - `tests/test_m19_execution.py` (2 passed — previously failed on shared DB / mock tick_value)
  - `tests/test_m15_backtesting.py` (passed)
  - `tests/test_autonomous_master_controller.py` (passed)
  - `tests/test_m20_m24_integration.py` (passed)
  - `tests/test_quant_master_pipeline.py` (passed)
- **Frontend TypeScript (`npx tsc --noEmit`):** **Exited `0` (0 errors)**.
- **Live Restart & Recovery:** FastAPI restarted on `127.0.0.1:8000`; `/health` `healthy`, `MT5 DEMO` `connected` (`$96,033.43`), `/api/v1/execution/reconciliation` `discrepancies: []`, `/api/v1/autonomous/status` `preflight_passed: True`.

---

## 6. Priority 6 — Infrastructure Gap Classification

| Component | Status | Classification | Notes |
|---|---|---|---|
| **DuckDB (`0` tables)** | Connected (`v2.0.1`) | **Optional** | Analytics/research cache; SQLite WAL stores all operational & backtest state. |
| **Redis** | Unavailable (`timeout`) | **Optional** | Explicit graceful fallback (`REDIS_ENABLED=false` in tests). |
| **Supabase** | `not_configured` | **Optional** | Local-only mode active; `SUPABASE_SERVICE_ROLE_KEY` unset. |
| **Economic Calendar (`0` events)** | `NO_LIVE_PROVIDER_CONFIGURED` | **Optional (blocks live news blackout)** | `fred_api` healthy; paid calendar key unset (no fake events fabricated). |
| **`BTCUSD` on `MetaQuotes-Demo`** | Unavailable (`Call failed`) | **Broker-dependent** | `MetaQuotes-Demo` only lists crypto ETFs (`BTC`, `BTCL`, `BTCO`, `FBTC`, `GBTC`). |

---

## 7. Strictly Separated Performance Metrics & Real-Account Readiness

| Metric | Observed Value |
|---|---|
| **Test Pass Rate (7 Core Isolated Backend Suites)** | **100% (`19/19` passed)** |
| **Frontend Typecheck (`tsc --noEmit`)** | **100% (`0` errors)** |
| **Live MT5 DEMO Performance (`m19_trades`, `16` closed)** | **Net PnL: `-$2,716.29` \| WR: `31.25%` \| PF: `0.0119` \| Exp: `-$169.77` \| Max DD: `$2,726.97`** |
| **M21 Shadow Signal Accuracy (`270` resolved / `785` pending)** | **`49.63%` (`134 W / 136 L`)** |
| **Paper Trading (`m17_trades`, `32` `EURUSD` trades)** | **Net PnL: `+$533.29` \| WR: `46.88%` \| PF: `1.7887` \| Exp: `+$16.67`** (Simulated only) |
| **Purged Walk-Forward OOS Strategy Profitability** | **No generalized positive OOS edge** (`0` strategies validated across multiple symbols/timeframes) |
| **Execution & Risk Reliability** | **High** (`allow_live_execution: false`, `0` reconciliation discrepancies, M18 blocks oversized/invalid orders) |

### Remaining Defects & Real-Account Readiness
- **Real-Account Readiness:** **NOT READY — DO NOT ENABLE `MT5 LIVE`.**
- **Remaining Gap:** While lot-sizing, M18 validation, shadow tracking, and isolated testing are fixed, **no strategy currently demonstrates a statistically credible, generalized out-of-sample trading edge after costs.** Live DEMO forward testing must resume when Forex markets reopen (Monday) with `TF_01/BR_01/MR_01/SC_01/RV_01` suspended from live capital until a validated strategy achieves multi-window OOS `PF > 1.3` and positive net expectancy.

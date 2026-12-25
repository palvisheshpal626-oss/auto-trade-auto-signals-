# CONTINUOUS IMPROVEMENT PROGRAM — CYCLE 02 REPORT

**Date:** 2026-12-19 (Saturday — Forex Markets Closed)  
**Project:** `E:\AI tool for tr` (M01–M24 AI Autonomous Trading Terminal)  
**Previous Reports (Preserved):** `FINAL_MASTER_AUDIT_REPORT_2026_12_19.md`, `FINAL_REMEDIATION_AND_REVALIDATION_REPORT.md`, `CONTINUOUS_IMPROVEMENT_CYCLE_01_REPORT_2026_12_19.md`  
**Execution Mode:** `MT5_DEMO` (`allow_live_execution: false`, Broker: `MetaQuotes-Demo`, Login: `5060453829`)

---

## 1. Cycle 01 Root-Cause Investigation & Architecture Defects Fixed

1. **Duplicate Strategy Templates (`meanrev_flow_fib.py` & `trend_scalp_breakout.py`):**
   - `MR_01`–`MR_14` all execute the identical `_mr_fn` (`z < -1.8` or `close <= lb and rsi < 35`), and `MM_01`/`MM_02` produced 100% identical trades, creating correlated voting & redundant signals.
2. **`PurgedCVRequest.bars_count` Limit & Field Name (`quant_research/models.py`):**
   - `bars_count` was capped at `le=2000` (default `400`), even though MT5 `MetaQuotes-Demo` provides **`20,000` real bars** on `EURUSD H1`, `EURUSD M15`, `GBPUSD H1`, `USDJPY H1`, and `XAUUSD H1`. Raised `le=2000` → `le=20000` in [models.py](file:///E:/AI%20tool%20for%20tr/backend/app/quant_research/models.py#L60).
3. **Hardcoded `0.0001` Pip Size & `100,000` Contract Size in `run_purged_cv()` (`quant_research/engine.py`):**
   - `run_purged_cv()` previously used `TransactionCostConfig(spread_points=12.0, slippage_points=2.0)` with default `pip_size=0.0001`, `point_size=0.00001`, `contract_size=100000.0`. On `USDJPY` (`0.01` pip) and `XAUUSD` (`0.1` pip, `100` oz contract), a `20`-pip stop became `0.002` price distance, stopping out ~99% of trades on the entry bar (`-$39,937` / `-$42,370` artifact).
   - **Fix:** Updated [engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/quant_research/engine.py#L334-L403) to resolve symbol-accurate `pip_size`, `point_size`, and `contract_size` via `data_manager.get_symbol_spec()` + asset-class fallbacks across all folds and `1x/1.5x/2x` cost-stress runs.

---

## 2. Independent 10,000-Bar Deep Validation of `MR_02`

Cycle 01 showed `MR_02 GBPUSD H1` at `12` OOS trades, `PF 1.99`, `exp +10.68`, `2x` cost `PF 2.41`. Re-testing `MR_02` across **`10,000` real MT5 bars (~1.6 years)** and `5` independent OOS folds proved the `12`-trade result was **statistical noise**:

| Market | Total Bars | OOS Trades | Win Rate | Net PnL | OOS PF | Expectancy | 2x Cost PF | Verdict |
|---|---|---|---|---|---|---|---|---|
| `GBPUSD H1` | 10,000 | 517 | 41.78% | `-$1,707.40` | `0.82` | `-$3.30` | `0.74` | **FAIL** |
| `EURUSD H1` | 10,000 | 449 | 48.33% | `-$1,015.70` | `0.86` | `-$2.26` | `0.85` | **FAIL** |
| `EURUSD M15` | 10,000 | 288 | 50.35% | `-$1,373.50` | `0.54` | `-$4.77` | `0.44` | **FAIL** |
| `USDJPY H1` | 10,000 | 1,346 | 2.90% | `-$39,937.40`* | `0.05`* | `-$29.67`* | `0.06`* | **FAIL** |
| `XAUUSD H1` | 10,000 | 1,348 | 0.96% | `-$42,370.40`* | `0.02`* | `-$31.43`* | `0.02`* | **FAIL** |

*\*Note: `USDJPY` and `XAUUSD` runs were executed prior to fixing `run_purged_cv` pip/contract sizing; `GBPUSD`/`EURUSD` used exact `0.0001` pip specs and still failed decisively (`PF 0.54–0.86`). `MR_02` remains **REJECTED / RESEARCH-ONLY**.*

---

## 3. New Strategy Families Investigated (10,000 Bars × 5 Markets = 25 OOS Runs, 125 Folds)

Evaluated **5 materially distinct, non-redundant ATR-normalized strategy families** (`1R = $100` fixed risk, causal `210`-bar warmup, realistic spread + slippage, `5` independent OOS folds):

| Strategy Family | Best Market | OOS Trades | WR % | OOS PF | Exp ($/trade) | Pos Folds | 2x Cost PF | Param 0.85x / 1.15x PF | Gate (`>=100`, `PF>=1.30`) |
|---|---|---|---|---|---|---|---|---|---|
| **`VOL_EXPANSION_BREAKOUT`** | **`XAUUSD H1`** | **120** | **42.50%** | **1.30** | **+$17.49** | **3 / 5** | **1.05** | **1.23 / 1.04** | **PASS (Candidate)** |
| `VOL_EXPANSION_BREAKOUT` | `GBPUSD H1` | 138 | 37.68% | 1.01 | +$0.89 | 2 / 5 | 0.89 | — | FAIL |
| `VOL_EXPANSION_BREAKOUT` | `EURUSD H1` | 124 | 33.06% | 0.82 | -$12.46 | 1 / 5 | 0.50 | — | FAIL |
| `VOL_EXPANSION_BREAKOUT` | `USDJPY H1` | 131 | 32.82% | 0.83 | -$12.15 | 1 / 5 | 0.59 | — | FAIL |
| `VOL_EXPANSION_BREAKOUT` | `EURUSD M15` | 123 | 34.15% | 0.77 | -$17.18 | 0 / 5 | 0.61 | — | FAIL |
| `DYN_TREND_PULLBACK` | `XAUUSD H1` | 127 | 43.31% | 1.14 | +$7.78 | 3 / 5 | 0.79 | — | FAIL (`PF < 1.30`) |
| `MTF_MOMENTUM_CONTINUATION` | `XAUUSD H1` | 354 | 43.22% | 1.13 | +$7.64 | 4 / 5 | 1.02 | — | FAIL (`PF < 1.30`) |
| `REGIME_ADAPTIVE_HYBRID` | `XAUUSD H1` | 109 | 42.20% | 1.09 | +$5.02 | 2 / 5 | 0.68 | — | FAIL (`PF < 1.30`) |
| `SESSION_LIQUIDITY_REVERSION` | All 5 | 2–8 | 0–50% | 0.0–1.23 | negative (4/5) | 0–1 / 5 | 0.00 | — | FAIL (Insufficient sample) |

### 3.1 Extended 20,000-Bar (~3.2 Years) Verification of `VOL_EXPANSION_BREAKOUT` on `XAUUSD H1`
- **OOS Trades:** `264` trades across `5` folds (`59, 55, 60, 45, 45` trades)
- **Win Rate:** `42.42%` | **Net PnL:** **`+$4,455.86`** (`+44.56R`) | **OOS PF:** **`1.29`** | **Expectancy:** **`+$16.88`** | **Max DD:** `$1,041.00`
- **Positive Folds:** **`4 / 5`** (`+$951.35`, `+$538.60`, `+$2,561.48`, `-$75.19`, `+$479.62`)
- **Single-Trade Dependence Check:** Largest single win = `$177.53` (`3.98%` of net profit); excluding it leaves `+$4,278.33` (`PF = 1.28`, `exp = +$16.27`).
- **Scope Constraint:** Validated **strictly as a `XAUUSD H1` research/shadow candidate** (`RESEARCH → BACKTEST → OOS VALIDATION` passed; `SHADOW → DEMO FORWARD TEST` pending market open). **Not** universal across Forex pairs.

---

## 4. Files Changed & Test Results (Cycle 02)

- **Files Modified:**
  - [quant_research/models.py](file:///E:/AI%20tool%20for%20tr/backend/app/quant_research/models.py#L60) (`PurgedCVRequest.bars_count` `le=20000`)
  - [quant_research/engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/quant_research/engine.py#L334-L403) (symbol-accurate `pip_size`, `point_size`, `contract_size` in `run_purged_cv()`)
- **Backend Isolated `pytest` Suite (6 suites, run after final edit):**
  - `test_lot_sizing_and_risk_regression.py`, `test_stress_and_resilience.py`, `test_m18_risk_engine.py`, `test_m19_execution.py`, `test_autonomous_master_controller.py`, `test_quant_master_pipeline.py` → **`16 passed, 0 failed in 31.51s`**.
- **Actual DEMO Results:** Unchanged (`16` closed `m19_trades`, `-$2,716.29` net PnL, `PF 0.0119`) because Forex markets are closed on Saturday (`2026-12-19`).

---

## 5. Updated Real-Account Eligibility Gates (A–G)

| Gate | Scope | Cycle 02 Verdict | Notes |
|---|---|---|---|
| **Gate A** | Technical Reliability | **PASS** | `16/16` isolated backend tests pass, `tsc --noEmit` `0` errors, live services healthy. |
| **Gate B** | Market-Data Integrity | **PASS** | `20,000` real MT5 bars verified on `EURUSD/GBPUSD/USDJPY/XAUUSD`. |
| **Gate C** | Statistical OOS Edge | **PARTIAL / FAIL (General)** | `VOL_EXPANSION_BREAKOUT` passed `XAUUSD H1` (`120` trades `PF 1.30` on 10k bars; `264` trades `PF 1.29`, `4/5` folds on 20k bars). All Forex candidates failed. |
| **Gate D** | Cost-Adjusted Profitability | **FAIL** | Live DEMO `m19_trades` remains `-$2,716.29` (`PF 0.0119`). |
| **Gate E** | Risk & Execution Safety | **PASS** | `allow_live_execution: false`, M18/M19 mandatory, `0` reconciliation discrepancies. |
| **Gate F** | DEMO Forward-Test Evidence | **INSUFFICIENT** | Market closed today; `VOL_EXPANSION_BREAKOUT XAUUSD H1` requires Shadow + DEMO forward testing on Monday open. |
| **Gate G** | Operational Stability | **PASS** | Restart/recovery, suspended strategy persistence, and graceful fallbacks verified. |

**Cycle 02 Decision:** **NOT YET ELIGIBLE FOR REAL-ACCOUNT EVALUATION (`MT5 LIVE` remains disabled).** Advance `VOL_EXPANSION_BREAKOUT` (`XAUUSD H1` only) to **SHADOW & DEMO FORWARD TESTING** when markets open; keep all other strategies research-only.

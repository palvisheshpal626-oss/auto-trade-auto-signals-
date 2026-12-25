# CYCLE 12 — COMPLETE MT5 DEMO MULTI-MARKET AUTONOMOUS TRADING VALIDATION REPORT

**Date:** 2026-12-19 15:37–16:36 IST (Saturday — Weekend Market Close)  
**Project Path:** `E:\AI tool for tr`  
**Execution Mode:** `MT5_DEMO` ONLY (`allow_live_execution = false`)  
**Frozen XAUUSD H1 Strategy:** `VOL_EXPANSION_BREAKOUT` (SHA-256: `e6116100b84e34f39ed5d046af37a9228a4fd8d7b96278df1388c6c27130df7d` — **MATCHED / UNTOUCHED**)

---

## 1. Connected Broker and DEMO Account Verification

Verified directly against live MT5 IPC (`MetaTrader5` Python package):
- **Company / Server:** `MetaQuotes Ltd.` / `MetaQuotes-Demo`
- **Account Login:** `5060453829` (`trade_mode: 0` = DEMO, `connected: true`, `trade_allowed: true`)
- **Currency / Leverage:** `USD` / `1:100`
- **Balance / Equity / Free Margin:** `$96,033.43` / `$96,033.43` / `$96,033.43`
- **Live Open MT5 Positions / Orders:** `0` positions, `0` pending orders

---

## 2. Total Discovered Instruments

Discovered **`13,133`** total broker symbols on `MetaQuotes-Demo`:
- **Forex:** `126` symbols (Majors, Minors, Exotics)
- **Metals:** `14` symbols (`XAUUSD`, `XAUEUR`, `XAUAUD`, `XAGUSD`, `XAGEUR`, `XPDUSD`, `XPTUSD`, `XAGAUD`, `XAUCHF`, `XAUGBP`, `ALUMINIUM`, `COPPER`, `LEAD`, `NICKEL`)
- **Stock Indexes:** `26` symbols (`US500`, `US30`, `USTEC`, `DE40`, `UK100`, `JPN225`, `HK50`, `AUS200`, etc.)
- **Nasdaq (Stocks, ETFs, Crypto ETFs, Warrants):** `12,967` symbols (including Crypto ETFs such as `BTC`, `ETH`, `FBTC`, `GBTC`, `ETHE`, and major US equities such as `AAPL`, `NVDA`)
- **Broker Trade Modes:** `11,174` `FULL` (`trade_mode=4`), `1,957` `DISABLED` (`trade_mode=0`, including all 26 `Indexes`), `2` `CLOSE_ONLY` (`trade_mode=3`, including `COPPER`)
- **Broker Gaps:** Native spot Crypto CFDs (e.g., `BTCUSD`) and Energy CFDs (`XTIUSD`, `UKOUSD`) are **not offered** on this `MetaQuotes-Demo` server.

---

## 3. Currently Open and Closed Instruments

- **Currently Open Markets (`tick_age <= 300s` & `trade_mode != 0`):** **`0`** across all `13,133` symbols at `2026-12-19 15:37–16:36 IST` (Saturday weekend market close; e.g., `EURUSD` last tick `~10.1h` old, `XAUUSD` last tick `~11.1h` old).
- **Currently Closed / Non-Tradable:** All `13,133` symbols are closed for weekend (`0` forced trades).

---

## 4. Successfully Scanned Instruments & Capability Inventory (37-Symbol Cross-Market Sample)

Every symbol in the 37-instrument cross-market sample was scanned independently without halting on closed or disabled symbols:

| Asset Class | Symbols Scanned | `trade_mode` | Contract Size | Tick Value (`tv` / `tv_loss`) | Status |
|---|---:|---:|---:|---:|---|
| **Forex Major** (`EURUSD`, `GBPUSD`, `USDJPY`, `USDCHF`, `USDCAD`, `AUDUSD`, `NZDUSD`) | `7` | `4` | `100,000` | `0.6459–1.1504` | `DATA_READY` |
| **Forex Minor** (`EURGBP`, `EURJPY`, `GBPJPY`, `AUDJPY`, `EURCHF`, `GBPCHF`, `EURAUD`, `GBPAUD`) | `8` | `4` | `100,000` | `0.6459–1.1504` | `DATA_READY` |
| **Forex Exotic** (`USDZAR`, `USDMXN`, `USDTRY`, `USDSEK`, `USDNOK`, `USDCNH`) | `6` | `4` | `100,000` | `0.0` (closed) / `0.0949–0.1490` | `DATA_READY` (`tv=0` fail-closed) |
| **Metals** (`XAUUSD`, `XAGUSD`, `XAUEUR`, `XPTUSD`, `XPDUSD`, `COPPER`) | `6` | `4` (`COPPER=3`) | `1` / `100` / `5,000` | `0.001` / `1.0` / `5.0` | `DATA_READY` (`COPPER` close-only) |
| **Stock Indexes** (`US500`, `US30`, `USTEC`, `DE40`, `UK100`, `JPN225`) | `6` | `0` (Disabled) | `1` / `10` / `100` | `0.01` / `0.1` / `100.0` | `BLOCKED` (Broker `trade_mode=0`) |
| **Crypto ETF / Equity (Nasdaq)** (`BTC`, `ETH`, `AAPL`, `NVDA`) | `4` | `4` | `1` | `0.01` | `DATA_READY` |

---

## 5. Historical Data Availability

- **Forex Majors, Minors, Exotics (21 pairs):** `1,000 / 1,000` bars across all 7 timeframes (`M1`, `M5`, `M15`, `M30`, `H1`, `H4`, `D1`).
- **Metals (6 instruments):** `1,000 / 1,000` bars on `M1–H4` for all 6, and `1,000` (`D1`) for precious metals (`918` `D1` bars for `COPPER`).
- **Stock Indexes (6 instruments):** `1,000` `H1` bars each and `1,000` `D1` bars (`616` `D1` bars for `UK100`).
- **Crypto ETFs & Equities (`BTC`, `ETH`, `AAPL`, `NVDA`):** `1,000 / 1,000` bars across all 7 timeframes (`M1–D1`).

---

## 6. Strategy Validation Results by Instrument & Timeframe (Walk-Forward CV)

Executed `20` rolling Walk-Forward CV runs (`4` folds, `1,000` real MT5 historical bars each, `BROKER_SPEC` spread + `$7.00/lot` commission):

| Symbol | TF | Strategy | Trades | Win Rate | Profit Factor | Net Profit | Expectancy | Max DD | Overfitting | Verdict |
|---|---|---|---:|---:|---:|---:|---:|---:|---|---|
| `EURUSD` | `H1` | `TF_01` | 59 | 28.81% | 0.777 | -$104.30 | -$1.77 | 2.01% | Yes | **FAIL** |
| `EURUSD` | `H1` | `MR_01` | 52 | 50.00% | 1.041 | +$15.40 | +$0.30 | 1.15% | No | **FAIL** (`PF<1.15`) |
| `EURUSD` | `H1` | `RV_01` | 48 | 54.17% | 1.532 | +$161.20 | +$3.36 | 1.17% | No | **PASS*** |
| `GBPUSD` | `H1` | `TF_01` | 63 | 25.40% | 0.775 | -$113.10 | -$1.80 | 1.29% | Yes | **FAIL** |
| `GBPUSD` | `H1` | `MR_01` | 57 | 52.63% | 1.460 | +$176.55 | +$3.10 | 1.46% | No | **PASS*** |
| `GBPUSD` | `H1` | `RV_01` | 59 | 55.93% | 1.435 | +$169.25 | +$2.87 | 1.26% | No | **PASS*** |
| `USDJPY` | `H1` | `TF_01` / `BR_01` / `RV_01` | 42–77 | 27.27–42.00% | 0.626–1.000 | -$24,286.95 to -$12.50 | Negative | 71.87–143.80% | Yes/No | **FAIL** |
| `AUDJPY` | `M15` | `TF_01` / `MR_01` | 37–52 | 26.92–62.16% | 0.503–1.311 | -$15,858.20 / +$6,177.05 | -304.97 / +166.95 | 54.10–83.46% | Yes/No | **FAIL** (`DD>10%`) |
| `USDSEK` | `H1` | `TF_01` / `MR_01` | 152–734 | 24.66–26.32% | 0.431–0.540 | -$6,245.80 / -$915.75 | Negative | 4.22–20.22% | Yes | **FAIL** |
| `XAUUSD` | `H1` | `TF_01` / `BR_01` / `RV_01` | 133–800 | 0.68–3.38% | 0.003–0.021 | -$2,112.60 to -$353.70 | Negative | 1.17–5.43% | Yes | **FAIL** |
| `XAGUSD` | `H1` | `TF_01` / `MR_01` | 89–289 | 31.46–33.22% | 0.855–0.947 | -$752.40 / -$682.90 | Negative | 9.61–21.95% | No/Yes | **FAIL** |
| `BTC` | `H1` | `TF_01` / `MR_01` | 86–215 | 0.00% | 0.000 | -$77.28 / -$30.77 | -$0.36 | 0.11–0.25% | Yes | **FAIL** |

\*`TF_01`, `BR_01`, `MR_01`, `SC_01`, and `RV_01` remain **SUSPENDED / RESEARCH-ONLY** in `quant_suspended_strategies` because they failed multi-market generalized OOS validation in prior cycles. Note also how fixed `30/60` pip stops in `BacktestConfig` failed on `XAUUSD`/`JPY`/`BTC`, reinforcing why ATR-scaled stops (`VOL_EXPANSION_BREAKOUT`) are required per asset class.

---

## 7. Genuine DEMO Orders and Executed Trades

- **New Cycle 12 Live Broker Orders:** **`0`** (all markets closed on Saturday `2026-12-19`; no artificial or forced trades placed).
- **Historical `m19_trades` Ledger:** `16` closed trades (`-$2,716.29` total realized P&L).

---

## 8. BUY / SELL / CLOSE Execution Results & 9. Broker Rejection Details

- **Isolated M19 Execution Lifecycle (`test_cycle12_multi_market_validation.py` + `test_m19_execution.py`):** Verified M18 approval gate, SL/TP mandatory enforcement, `MT5_DEMO` lock (`allow_live_execution=False`), and safe handling of broker `retcode=10018` (`Market closed`) rejection without recording simulated fills as live trades.

---

## 10. M18 Risk Protection & 11. Daily Loss / Exposure Protection Results

Verified across `test_cycle12_multi_market_validation.py`, `test_lot_sizing_and_risk_regression.py`, `test_m18_risk_engine.py`, and `test_cycle11_multi_pair_forex.py`:
- **Instrument-Specific Sizing:** `EURUSD` (`cs=100k, tv=1.0`) → `1.92` lots; `XAGUSD` (`cs=5000, tv=5.0`) → `0.15` lots; `USDZAR` (`tv=0.0`) → **`0.0` lots (fail-closed)**.
- **R20 Oversized Volume Rejection:** Explicit `suggested_volume=14.67` rejected by `R20` (`R20_SUGGESTED_VOLUME_EXCEEDS_RISK`).
- **R05 Stale Tick Rejection:** `36,000s` stale quote rejected by `R05`.
- **R01 Kill Switch:** Blocks all new trade intents immediately when activated.
- **Correlated Exposure (`R22/R23`):** Verified active in `test_cycle11_multi_pair_forex.py`.

---

## 12. Reconciliation Results

- **Live Broker vs SQLite:** `0` open MT5 positions, `0` pending MT5 orders, `0` `m19_positions` rows (`OPEN`), `0` discrepancies.
- **M19 `reconcile_once()` Under Disconnect:** Handled safely without crashing (`test_cycle12_m19_execution_lifecycle_and_failure_recovery`).

---

## 13. Failure and Recovery Test Results

All **`19 passed, 0 failed in 23.52s`** across `test_cycle12_multi_market_validation.py`, `test_cycle11_multi_pair_forex.py`, `test_forward_monitor_persistence.py`, `test_lot_sizing_and_risk_regression.py`, `test_m18_risk_engine.py`, `test_m19_execution.py`, and `test_stress_and_resilience.py` — covering MT5 disconnect, broker rejection (`10018`), stale ticks, missing `tick_value`, Redis unavailable fallback, SQLite worker failure fail-closed, duplicate signal (`R04`), high spread (`R06`), and kill switch (`R01`).

---

## 14. Outstanding Defects & 15. Historical `-$2,716.29` DEMO Loss Investigation

- **-$2,716.29 Historical Loss Root Cause (Confirmed in SQLite `m19_trades`):**
  1. `mtrd_6cdb46af3a` (`GBPCHF BUY 14.67 lots`): **`-$1,144.96`** (`TF_01`, `BROKER_RECONCILED_CLOSE`)
  2. `mtrd_0016a54ef3` (`AUDUSD SELL 13.11 lots`): **`-$943.92`** (`MR_01`, `BROKER_RECONCILED_CLOSE`)
  3. `mtrd_2ccff2ea4d` (`EURCAD SELL 12.98 lots`): **`-$619.13`** (`BR_01`, `BROKER_RECONCILED_CLOSE`)
  - Combined = `-$2,708.01` (`99.70%` of `-$2,716.29`), caused by the previously fixed `get_symbol_spec()` `tick_value=1.0` fallback and missing `R20` explicit volume cap (both remediated and regression-tested).
- **Outstanding Gaps:**
  - Weekend close (`0` open markets on Saturday) prevented live broker order round-trips during this session.
  - Native spot Crypto CFDs and Energy CFDs are unavailable on `MetaQuotes-Demo`, and all 26 `Indexes` have `trade_mode=0` (`DISABLED`).
  - M21 `m21_shadow_outcomes` currently holds `134 WIN`, `136 LOSS`, `785 PENDING` (`49.63%` resolved WR).

---

## 16. Genuine Forward-Test Outcomes

- `VOL_EXPANSION_BREAKOUT` (`XAUUSD H1`): `0` forward trades executed yet (`WAITING_FOR_MARKET`, SHA-256 verified).
- All Forex/Metals/Crypto ETF instruments remain in `DATA_READY` / `STRATEGY_RESEARCH` (no unvalidated strategies promoted).

---

## 17. MT5 LIVE Protection Verification

- `MT5ExecutionEngine.settings.execution_mode == MT5_DEMO` and `allow_live_execution == False` enforced at startup and verified in `test_cycle12_m19_execution_lifecycle_and_failure_recovery`.
- **Final Acceptance Verdict:** **NOT READY FOR REAL-ACCOUNT TRADING.** Technical reliability, broker discovery, M18 risk controls, and M19 safety gates **PASS**; statistical OOS multi-market strategy edge and live DEMO forward-test sample size remain **FAIL / INSUFFICIENT** until weekday market open.

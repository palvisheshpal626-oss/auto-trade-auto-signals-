# CONTINUOUS IMPROVEMENT PROGRAM — CYCLE 04 REPORT
## `XAUUSD H1` Controlled DEMO Forward Testing & Broker Cross-Check

**Date:** 2026-12-19 (Saturday — Forex & Gold Markets Closed)  
**Project:** `E:\AI tool for tr` (M01–M24 AI Autonomous Trading Terminal)  
**Candidate:** `VOL_EXPANSION_BREAKOUT` (v1.0.0, strictly scoped to `XAUUSD H1`)  
**Execution Mode:** `MT5_DEMO` (`allow_live_execution: false`, Broker: `MetaQuotes-Demo`, Login: `5060453829`)

---

## 1. Candidate Freeze & Scope Verification

- **Frozen SHA-256 Hash (`_build_volatility_regime` + frozen parameters):**
  `e6116100b84e34f39ed5d046af37a9228a4fd8d7b96278df1388c6c27130df7d`
- **Frozen Parameters:** `atr_period=14`, `squeeze_ratio=0.90`, `expansion_mult=1.25`, `donchian_bars=20`, `sl_atr=1.8`, `tp_atr=3.2`, `symbol=XAUUSD`, `timeframe=H1`.
- **Scope Guard Verified:** Tested `EURUSD H1`, `GBPUSD H1`, `XAUUSD M15`, `XAUUSD H4` → all returned `HOLD`.

---

## 2. Broker Specification & M18 `order_calc_profit()` Cross-Check

### 2.1 Live MT5 `XAUUSD` Specification
- `digits`: `2` | `point`: `0.01` | `trade_tick_size`: `0.01` | `trade_tick_value`: `1.0` | `trade_tick_value_loss`: `1.0`
- `trade_contract_size`: `100.0` | `volume_min`: `0.01` | `volume_max`: `100.0` | `volume_step`: `0.01`
- Latest tick (`2026-12-18T22:59:59+00:00`): `bid = 3647.33`, `ask = 3647.56`, `spread = 23` points.

### 2.2 M18 `order_calc_profit()` Cross-Check Implemented & Verified
- **Enhancement ([risk/engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/risk/engine.py#L1125-L1158)):** Added live MT5 `order_calc_profit()` cross-check in M18 `R20`. If `abs(mt5_order_calc_profit)` differs above `sizing.risk_amount * 1.10` (>10% tolerance), M18 rejects with `R20_BROKER_RISK_MISMATCH`.
- **Direct Broker Check (`$96,033.43` equity, `0.4%` = `$384.13`, `$20.00` SL):**
  - `DynamicPositionSizer` → **`0.19 lots`**, `estimated_loss_at_sl = $380.00`.
  - `mt5.order_calc_profit(ORDER_TYPE_BUY, "XAUUSD", 0.19, 3647.33, 3627.33)` → **`-$380.0`** (exact `0.00` difference).
- **Regression Test Added ([test_lot_sizing_and_risk_regression.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_lot_sizing_and_risk_regression.py#L261-L326)):** `test_m18_rejects_mt5_order_calc_profit_risk_mismatch` verified `R20_BROKER_RISK_MISMATCH` rejection.

---

## 3. Controlled DEMO Forward-Test Evidence (Market-Closed Status)

- **Market State:** `XAUUSD` is closed on Saturday (`2026-12-19`, last tick `2026-12-18T22:59:59Z`).
- **Signals Evaluated:** `1` (`2026-12-19` latest closed Friday bar → `HOLD`: `"No volatility contraction-expansion breakout."`).
- **Live `XAUUSD` DEMO Executions (`m19_trades`):** **`0`** (no trades forced or fabricated).
- **Shadow `XAUUSD` Outcomes (`m21_shadow_outcomes`):** **`0`**.
- **Required Forward Sample Remaining:** `0 / 100` resolved `MT5_DEMO` forward outcomes collected so far.

---

## 4. Revalidation Test Results (Post-Final-Edit)

- **Isolated Backend `pytest` (5 suites):** **`12 passed, 0 failed in 61.66s`**:
  - `tests/test_lot_sizing_and_risk_regression.py` (5 passed, including `test_m18_rejects_mt5_order_calc_profit_risk_mismatch`)
  - `tests/test_stress_and_resilience.py` (2 passed)
  - `tests/test_m18_risk_engine.py` (1 passed)
  - `tests/test_m19_execution.py` (2 passed)
  - `tests/test_m12_m14_strategies.py` (2 passed)

---

## 5. Updated Eligibility Gates (A–G) & Safety Decision

| Gate | Scope | Verdict | Notes |
|---|---|---|---|
| **Gate A** | Technical Reliability | **PASS** | `12/12` isolated safety/strategy tests pass; candidate frozen (`SHA-256` recorded). |
| **Gate B** | Market-Data Integrity | **PASS** | `XAUUSD` broker specs & `order_calc_profit()` cross-check exact (`$380.00`). |
| **Gate C** | Statistical OOS Edge (`XAUUSD H1`) | **PASS (Candidate)** | Cycle 03 `20k` OOS: `254` trades, `5/5` folds positive, `PF 1.34`, `+$19.32`/trade. |
| **Gate D** | Cost-Adjusted Profitability (Live) | **FAIL** | Overall `m19_trades` `-$2,716.29` (`PF 0.0119`); `0` `XAUUSD` live DEMO trades yet. |
| **Gate E** | Risk & Execution Safety | **PASS** | `allow_live_execution: false`, M18 `R20_BROKER_RISK_MISMATCH` active, M19 mandatory. |
| **Gate F** | DEMO Forward-Test Evidence | **INSUFFICIENT** | `0 / 100` live `XAUUSD H1` DEMO forward outcomes (Saturday market close). |
| **Gate G** | Operational Stability | **PASS** | Reconciliation & restart recovery verified. |

**Safety Decision:** `VOL_EXPANSION_BREAKOUT` (`XAUUSD H1` only) remains **DEMO-ONLY / AWAITING MARKET OPEN FORWARD COLLECTION**. `MT5_LIVE` remains permanently disabled.

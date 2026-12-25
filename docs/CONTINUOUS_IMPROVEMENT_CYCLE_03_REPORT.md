# CONTINUOUS IMPROVEMENT PROGRAM — CYCLE 03 REPORT
## `XAUUSD H1` Forward Validation & Strategy Robustness

**Date:** 2026-12-19 (Saturday — Forex & Gold Markets Closed)  
**Project:** `E:\AI tool for tr` (M01–M24 AI Autonomous Trading Terminal)  
**Candidate Under Audit:** `VOL_EXPANSION_BREAKOUT` (strictly scoped to `XAUUSD H1`)  
**Execution Mode:** `MT5_DEMO` (`allow_live_execution: false`, Broker: `MetaQuotes-Demo`, Login: `5060453829`)

---

## 1. Code & Parameter Audit (`VOL_EXPANSION_BREAKOUT`)

Implemented and verified in [vol_quant_news_ml_hybrid.py](file:///E:/AI%20tool%20for%20tr/backend/app/strategies/library/vol_quant_news_ml_hybrid.py#L60-L138) under `StrategyCategory.VOLATILITY_REGIME`:
- **Strict Scope Guard:** Returns `HOLD` on any symbol != `XAUUSD` or timeframe != `H1`.
- **Causal Indicator Logic (Zero Look-Ahead):**
  - `ATR(14)` computed via EMA (`k = 2/15`) on `TrueRange` over causal window `candles[-70:]` (`>= 66` bars required).
  - **Contraction (Squeeze) on bar `i - 1`:** `ATR[i - 1] < 0.90 * mean(ATR[i - 51 : i - 1])`.
  - **Expansion on bar `i`:** `(high[i] - low[i]) > 1.25 * ATR[i]`.
  - **Breakout Entry:** `close[i] > max(high[i - 21 : i - 1])` (`BUY`) or `close[i] < min(low[i - 21 : i - 1])` (`SELL`).
- **Protective Exits & Costs:** `1.8 * ATR` protective SL, `3.2 * ATR` TP (`1.78R`), `1.0x` base cost = `25`-pt spread + `2`-pt slippage per side.
- **M12–M14 Integration Test:** `pytest tests/test_m12_m14_strategies.py` → **`2 passed in 27.23s`**.

---

## 2. Independent OOS Statistical Validation (Fold-by-Fold)

### 2.1 `20,000`-Bar Chronological Purged Walk-Forward (`2024-02-14` → `2026-12-18`, ~2.8 Years)
| Fold | Window (UTC) | Trades | Win Rate | Net PnL (`1R=$100`) | PF | Expectancy | Max DD | Max Consec Losses |
|---|---|---|---|---|---|---|---|---|
| **Fold 1** | `2024-02-14` → `2024-09-05` | 58 | 43.10% | `+$1,052.17` | `1.31` | `+$18.14` | `$1,015.64` | 10 |
| **Fold 2** | `2024-09-05` → `2025-04-01` | 53 | 39.62% | `+$463.01` | `1.14` | `+$8.74` | `$507.59` | 5 |
| **Fold 3** | `2025-04-01` → `2025-10-23` | 57 | 52.63% | `+$2,585.71` | `1.95` | `+$45.36` | `$629.91` | 6 |
| **Fold 4** | `2025-10-23` → `2026-05-21` | 42 | 38.10% | `+$225.74` | `1.09` | `+$5.37` | `$929.12` | 7 |
| **Fold 5** | `2026-05-21` → `2026-12-18` | 44 | 40.91% | `+$580.10` | `1.22` | `+$13.18` | `$827.62` | 6 |
| **Aggregate (20k)** | **All 5 Folds** | **254** | **43.31%** | **`+$4,906.73`** | **`1.34`** | **`+$19.32`** | **`$1,015.64`** | **10** |

- **Largest-Win Exclusion (20k):** Max single trade = `+$177.53` (`3.62%` of total net profit). Excluding it: `253` trades, `43.08%` WR, `+$4,729.20`, **`PF = 1.33`**, `exp = +$18.69`.
- **By Market Regime (20k):**
  - `TRENDING (ADX >= 22)`: `220` trades, `41.36%` WR, `+$3,060.47`, `PF 1.23`, `exp +$13.91`, `max_dd $913.85`.
  - `RANGING (ADX < 22)`: `34` trades, `55.88%` WR, `+$1,846.26`, `PF 2.22`, `exp +$54.30`, `max_dd $330.69`.

### 2.2 `10,000`-Bar Chronological Purged Walk-Forward (`2025-07-14` → `2026-12-18`)
| Fold | Window (UTC) | Trades | Win Rate | Net PnL (`1R=$100`) | PF | Expectancy | Max DD | Max Consec Losses |
|---|---|---|---|---|---|---|---|---|
| **Fold 1** | `2025-07-14` → `2025-10-23` | 29 | 58.62% | `+$1,795.04` | `2.48` | `+$61.90` | `$304.41` | 3 |
| **Fold 2** | `2025-10-23` → `2026-02-04` | 23 | 43.48% | `+$465.60` | `1.36` | `+$20.24` | `$929.12` | 7 |
| **Fold 3** | `2026-02-04` → `2026-05-21` | 19 | 31.58% | **`-$239.86`** | `0.82` | `-$12.62` | `$601.44` | 6 |
| **Fold 4** | `2026-05-21` → `2026-09-04` | 26 | 46.15% | `+$721.90` | `1.51` | `+$27.77` | `$295.28` | 2 |
| **Fold 5** | `2026-09-04` → `2026-12-18` | 18 | 33.33% | **`-$141.80`** | `0.88` | `-$7.88` | `$827.62` | 6 |
| **Aggregate (10k)** | **All 5 Folds** | **115** | **44.35%** | **`+$2,600.88`** | **`1.40`** | **`+$22.62`** | **`$929.12`** | **7** |

---

## 3. Transaction-Cost Stress Results (Final 35% OOS Tail of `20,000` Bars)

| Cost Multiplier | Spread + Slippage | Trades | Win Rate | Net PnL | PF | Expectancy | Max DD |
|---|---|---|---|---|---|---|---|
| **1.0×** | `25.0` pts + `2.0` pts | 93 | 41.94% | `+$1,490.74` | `1.27` | `+$16.03` | `$929.12` |
| **1.5×** | `37.5` pts + `3.0` pts | 93 | 41.94% | `+$1,469.39` | `1.27` | `+$15.80` | `$932.57` |
| **2.0×** | `50.0` pts + `4.0` pts | 94 | 41.49% | `+$1,346.97` | `1.24` | `+$14.33` | `$936.00` |

---

## 4. Risk Sizing, Shadow & Live DEMO Status

- **Live MT5 `XAUUSD` Spec & Market State:** `digits: 2`, `point: 0.01`, `trade_tick_size: 0.01`, `trade_tick_value_loss: 1.0`, `trade_contract_size: 100.0`, `spread: 23` pts, last tick `2026-12-18T22:59:59+00:00` (`bid: 3647.33`, `ask: 3647.56`). **Market is currently closed (Saturday `2026-12-19`).**
- **Latest Bar Signal (`VOL_EXPANSION_BREAKOUT`):** `HOLD` (`"No volatility contraction-expansion breakout."`).
- **M18 `DynamicPositionSizer` Verification (`$96,033.43` equity, `0.4%` risk = `$384.13`, `$20.00` SL):**
  - `calculated_lots = 0.19`, `estimated_loss_at_sl = $380.00`, `estimated_margin = $692.99` (strictly within `$384.13` cap).
- **Shadow & DEMO Execution Counts on `XAUUSD`:** `0` shadow outcomes, `0` `m19_trades` (`0` fabricated trades).

---

## 5. Defects Discovered & Fixed in Cycle 03
1. `VOL_EXPANSION_BREAKOUT` existed only in Cycle 02 research scripts; registered cleanly into M12 [vol_quant_news_ml_hybrid.py](file:///E:/AI%20tool%20for%20tr/backend/app/strategies/library/vol_quant_news_ml_hybrid.py#L60-L138) so live DEMO and research share identical source code.

---

## 6. Updated Eligibility Gates (A–G) & Final Candidate Status

| Gate | Scope | Verdict | Notes |
|---|---|---|---|
| **Gate A** | Technical Reliability | **PASS** | `test_m12_m14_strategies.py` (`2/2` passed), `16/16` isolated core tests passed. |
| **Gate B** | Market-Data Integrity | **PASS** | `20,000` real `XAUUSD H1` MT5 bars verified (`0` corrupt bars). |
| **Gate C** | Statistical OOS Edge (`XAUUSD H1`) | **PASS (Candidate)** | `254` OOS trades, `5/5` positive 20k folds, `PF 1.34`, `+$19.32`/trade, `PF 1.33` ex-best-trade, `2x` cost `PF 1.24`. |
| **Gate D** | Cost-Adjusted Profitability (Live) | **FAIL** | Overall `m19_trades` remains `-$2,716.29` (`PF 0.0119`); `0` live `XAUUSD` DEMO trades yet. |
| **Gate E** | Risk & Execution Safety | **PASS** | `allow_live_execution: false`, M18/M19 mandatory, `XAUUSD` `0.19`-lot sizing verified. |
| **Gate F** | DEMO Forward-Test Evidence | **INSUFFICIENT** | Market closed on Saturday (`2026-12-19`); `0` live `XAUUSD H1` DEMO trades executed yet. |
| **Gate G** | Operational Stability | **PASS** | Restart/recovery & reconciliation verified (`0` discrepancies). |

### Final Candidate Decision
`VOL_EXPANSION_BREAKOUT` (`XAUUSD H1` only) is **DEMO FORWARD-TEST ELIGIBLE** (and **Shadow-eligible**), **NOT** yet approved for real-account evaluation (`Gate D` and `Gate F` require genuine live `MT5_DEMO` forward-test evidence once markets reopen). `MT5_LIVE` remains permanently disabled.

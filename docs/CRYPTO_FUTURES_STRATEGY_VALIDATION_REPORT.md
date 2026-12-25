# Crypto Futures Strategy Validation Report

**Generated UTC:** `2026-12-22T20:35:00Z`  
**Evidence Snapshot:** `cf_final_evidence.json` (`50` persisted rows in `cf_strategy_validations`, `2026-12-22T20:14Z–20:16Z`), `pytest` (`task-11713`: `22 passed`).  
**Module:** `backend/app/crypto_futures/strategies.py` (`STRATEGY_REGISTRY`, 10 distinct families).

## 1. Existing Strategy Audit & Distinct Crypto Futures Registry

All 10 strategies have independent entry/exit/invalidation logic, version (`1.0.0`), parameters, supported timeframes, market-regime eligibility, and closed-bar evaluation (zero lookahead):

| Strategy ID | Supported TFs | Requires Live Deriv / OF | Eligible Regimes |
|---|---|---|---|
| `CF_TREND_FOLLOWING` | `M15, M30, H1, H4, D1` | No / No | `STRONG_UPTREND`, `UPTREND`, `STRONG_DOWNTREND`, `DOWNTREND` |
| `CF_MOMENTUM` | `M5, M15, M30, H1, H4` | No / No | `UPTREND`, `STRONG_UPTREND`, `DOWNTREND`, `STRONG_DOWNTREND`, `BREAKOUT` |
| `CF_BREAKOUT_RETEST` | `M15, M30, H1, H4` | No / No | `BREAKOUT`, `LOW_VOLATILITY` |
| `CF_MEAN_REVERSION` | `M15, M30, H1, H4` | No / No | `RANGING`, `LOW_VOLATILITY` |
| `CF_VOL_EXPANSION` | `M15, M30, H1, H4` | No / No | `LOW_VOLATILITY`, `BREAKOUT`, `HIGH_VOLATILITY` |
| `CF_PULLBACK_CONTINUATION` | `M15, M30, H1, H4` | No / No | `UPTREND`, `STRONG_UPTREND`, `DOWNTREND`, `STRONG_DOWNTREND` |
| `CF_RANGE_TRADING` | `M15, M30, H1, H4` | No / No | `RANGING`, `LOW_VOLATILITY` |
| `CF_FUNDING_BASIS_MEAN_REV` | `M15, H1, H4` | **Yes / No** | `RANGING`, `HIGH_VOLATILITY`, `REVERSAL` |
| `CF_ORDERFLOW_CONFIRMATION` | `M1, M5, M15, M30, H1` | **No / Yes** | `UPTREND`, `STRONG_UPTREND`, `DOWNTREND`, `STRONG_DOWNTREND`, `REVERSAL` |
| `CF_MTF_CONFLUENCE` | `M15, M30, H1, H4` | No / No | `STRONG_UPTREND`, `UPTREND`, `STRONG_DOWNTREND`, `DOWNTREND`, `BREAKOUT`, `REVERSAL` |

**Fail-Closed Rules:**
- Derivatives- or order-flow-dependent strategies return `INSUFFICIENT_DATA` whenever live derivatives/order-flow inputs are absent — never fabricated from OHLCV.
- `FuturesRegime.UNCERTAIN` has an empty eligible-strategy list (`[]`); no directional signal is forced.
- When a strategy emits `LONG`/`SHORT` in an ineligible regime, `CryptoFuturesEngine` downgrades it to `WAIT` and appends an explicit rejection reason (e.g., `Regime RANGING ineligible for CF_ORDERFLOW_CONFIRMATION`).
- Minimum SL distance floor is `25 bps` (`max(atr * sl_mult, entry * 0.0025)`) to prevent micro-noise stops.

## 2. Independent Validation Matrix Results (`50` Runs: `10` Strategies × `5` H1 Symbols)

Symbols tested: `BTCUSDT`, `ETHUSDT`, `BNBUSDT`, `SOLUSDT`, `XRPUSDT` (`H1`, `1,000` closed bars, `2026-11-11` → `2026-12-22`).

| Validation Status | Count | Meaning |
|---|---|---|
| `VALIDATED_OOS` | **`0 / 50`** | None met `oos_trades >= 15`, `oos_expectancy_r > 0`, AND `stress_1.5x_expectancy_r > 0`. |
| `INSUFFICIENT_SAMPLE` | **`40 / 50`** | All 8 OHLCV-testable families across 5 symbols produced `< 15` OOS trades on 1,000 H1 bars (`31` runs had `>= 1` OOS trade, max `13`). |
| `NOT_TESTED_NEEDS_DERIVATIVES` | **`10 / 50`** | `CF_FUNDING_BASIS_MEAN_REV` (5) + `CF_ORDERFLOW_CONFIRMATION` (5) honestly require historical derivatives/order-flow archives. |

**Notable Observed Runs (Strictly `INSUFFICIENT_SAMPLE` — NOT Promoted):**
- `CF_MOMENTUM | SOLUSDT H1`: `oos=11`, WR `54.55%`, PF `2.182`, base exp `+0.5912R`, WF (`n=25`) `+0.1358R`, 1.5x stress `+0.5383R`, MC p50 `+6.492R` (`85.9%` pos) — **still `INSUFFICIENT_SAMPLE` (`11 < 15`)**.
- `CF_MOMENTUM | ETHUSDT H1`: `oos=12`, WR `41.67%`, PF `1.485`, base exp `+0.3144R`, WF (`n=24`) `+0.3222R`, 1.5x stress `+0.2589R`, `sl-20%` `-0.1264R` (sensitive!).
- `CF_MOMENTUM | XRPUSDT H1`: `oos=11`, WR `45.45%`, PF `1.551`, base exp `+0.3074R`, WF (`n=21`) `+0.3449R`, `sl+20%` `-0.112R`.
- `CF_PULLBACK_CONTINUATION | BNBUSDT H1`: `oos=13`, WR `23.08%`, PF `0.599`, exp `-0.3213R`, WF `-0.3973R`.
- `CF_PULLBACK_CONTINUATION | BTCUSDT H1`: `oos=11`, WR `18.18%`, PF `0.548`, exp `-0.3736R`, WF `-0.2438R`.
- `CF_TREND_FOLLOWING | ETHUSDT H1`: `oos=10`, WR `30.0%`, PF `0.466`, exp `-0.4043R`, WF `-0.6569R`.
- `CF_BREAKOUT_RETEST | BTCUSDT H1`: `oos=9`, WR `22.22%`, PF `0.405`, exp `-0.5143R`.

> **Key Finding:** The same strategy (`CF_BREAKOUT_RETEST`, `CF_MOMENTUM`) flips sharply between positive and negative expectancy across symbols (`BTCUSDT` vs `ETHUSDT`/`SOLUSDT`), confirming §10's warning: no strategy may be copied across every symbol and claimed validated.

## 3. Readiness Gate Impact

- Gate #3 (`Strategy-specific out-of-sample validation`): **`FAIL`** (`0/50 strategy-symbol-TF runs VALIDATED_OOS`).
- Strategies remain `SHADOW_ONLY` (`execution_eligible = false`).

## 4. Final Verdict

- **IMPLEMENTED:** 10 distinct strategy families with independent parameters, timeframes, regime gates, derivatives/order-flow fail-closed guards, and SQLite validation persistence.
- **VERIFIED:** All `50/50` strategy-symbol-TF rows persisted and exposed in UI Tab 5 (`Validation & Readiness Gates`); `test_backtester_and_derivatives_strategy_honesty` passed (`pytest`: `22 passed`).
- **PARTIALLY VERIFIED:** Preliminary `CF_MOMENTUM` H1 signal behavior on `SOLUSDT`/`ETHUSDT`/`XRPUSDT` (`11–12` OOS trades; promising directionally, NOT statistically valid due to small sample and SL sensitivity).
- **FAILED:** **Gate #3 (`0/50 VALIDATED_OOS`)** — no strategy currently passes production OOS validation.
- **NOT TESTED:** Deeper multi-year historical candle backtests (`>= 5,000–15,000` H1/M15 bars) and historical OI/funding/order-flow archive tests for `CF_FUNDING_BASIS_MEAN_REV` and `CF_ORDERFLOW_CONFIRMATION`.
- **NOT READY FOR LIVE:** `0` validated strategies.

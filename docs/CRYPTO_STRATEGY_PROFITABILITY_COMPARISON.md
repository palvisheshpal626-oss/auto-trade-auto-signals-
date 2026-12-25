# Crypto Strategy Profitability Comparison

**Generated UTC:** `2026-12-23T05:27:00Z`  
**Source Database:** `E:\AI tool for tr\data\sqlite\trading_system.db` (`cf_strategy_validations` = `50` rows; `cf_signals` = `105` snapshot rows)  
**Historical Archive Used:** DuckDB `cf_candles` = `36,388` rows (`4,500` H1 closed bars each for `BTCUSDT`, `ETHUSDT`, `BNBUSDT`, `SOLUSDT`, `XRPUSDT`, spanning `2026-06-18T17:00Z` → `2026-12-23T04:00Z` = `187.5 days`).

## 1. Critical Empirical Discovery: Single-Tail False Positives Caught & Rejected

Expanding `BTCUSDT` and `ETHUSDT` H1 validations from `1,000` bars (`41.7 days`) to **`4,500` bars (`187.5 days`)** broke the small-sample bottleneck (`oos = 29–53` trades for trend/momentum/breakout/pullback!).

Two `ETHUSDT` runs initially showed `VALIDATED_OOS` under the old 30%-tail rule, **but failed combined 3-fold Walk-Forward CV and/or drawdown limits**:
- `CF_MOMENTUM | ETHUSDT H1` (`4,500` bars): 30% OOS tail `+0.1856R` (`n=51`, `s15=+0.124R`, `s20=+0.0481R`, `MC p50=+9.18R, 78.3%`), **BUT 3-fold WF (`n=126`) = `-0.1176R` AND `max DD = 10.485R > 10.0R`** → **Reclassified `FRAGILE_STRESS`**.
- `CF_BREAKOUT_RETEST | ETHUSDT H1` (`4,500` bars): 30% OOS tail `+0.0901R` (`n=29`, `s15=+0.0329R`, `s20=-0.0368R`), **BUT 3-fold WF (`n=60`) = `-0.0293R`** → **Reclassified `FRAGILE_STRESS`**.

`backtester.py` was tightened to require **all four**: `oos_trades >= 15`, `oos_exp > 0`, `s15_exp > 0`, **`wf_exp > 0`**, and **`oos_dd <= 10.0R`**. Regression test `test_backtester_rejects_negative_walkforward_single_tail` passed (`28/28` total suite).

## 2. Final Reconciled 50-Run Validation Distribution (Tightened Gate)

- **`VALIDATED_OOS`:** **`0 / 50`**
- **`NEGATIVE_EXPECTANCY`:** **`7 / 50`**
- **`FRAGILE_STRESS`:** **`3 / 50`** (`BTCUSDT` Pullback, `ETHUSDT` Momentum, `ETHUSDT` Breakout Retest)
- **`POSITIVE_BUT_INSUFFICIENT_SAMPLE`:** **`1 / 50`** (`BTCUSDT` MeanReversion `oos=3, +0.5797R`)
- **`INSUFFICIENT_SAMPLE`:** **`29 / 50`** (`BNB/SOL/XRP` still at `1,000`-bar Dec 22 runs + low-frequency strategies)
- **`NOT_TESTED_NEEDS_DERIVATIVES`:** **`10 / 50`** (`CF_FUNDING_BASIS_MEAN_REV` × `5`, `CF_ORDERFLOW_CONFIRMATION` × `5`)

## 3. Complete `4,500`-Bar H1 Results (`BTCUSDT` & `ETHUSDT`, `16 / 16` Completed)

| Strategy | Symbol | Status (Tightened) | OOS n | WR% | PF | Base Exp R | WF n / Exp R | 1.5x / 2.0x R | Max DD (R) | MC p50 / %Pos | Degrad. |
|---|---|---|---:|---:|---:|---:|---|---|---|---|---|
| `CF_TREND_FOLLOWING` | `BTCUSDT` | `NEGATIVE_EXPECTANCY` | `49` | `30.61` | `0.989` | `-0.0081` | `106 / -0.2112` | `-0.0678 / -0.1406` | `9.353` | `-0.90 / 47.9%` | No |
| `CF_TREND_FOLLOWING` | `ETHUSDT` | `NEGATIVE_EXPECTANCY` | `48` | `25.00` | `0.602` | `-0.3143` | `108 / -0.2869` | `-0.3666 / -0.4306` | `19.935` | `-15.24 / 7.4%` | No |
| `CF_MOMENTUM` | `BTCUSDT` | `NEGATIVE_EXPECTANCY` | `50` | `32.00` | `0.870` | `-0.1000` | `123 / -0.2177` | `-0.1703 / -0.2571` | `10.060` | `-5.77 / 30.7%` | No |
| `CF_MOMENTUM` | `ETHUSDT` | `FRAGILE_STRESS` | `51` | `39.22` | `1.294` | `+0.1856` | **`126 / -0.1176`** | `+0.1240 / +0.0481` | **`10.485`** | `+9.18 / 78.3%` | No |
| `CF_BREAKOUT_RETEST` | `BTCUSDT` | `NEGATIVE_EXPECTANCY` | `30` | `30.00` | `0.956` | `-0.0339` | `78 / +0.0055` | `-0.1063 / -0.1955` | `6.768` | `-1.35 / 43.5%` | No |
| `CF_BREAKOUT_RETEST` | `ETHUSDT` | `FRAGILE_STRESS` | `29` | `34.48` | `1.140` | `+0.0901` | **`60 / -0.0293`** | `+0.0329 / -0.0368` | `6.394` | `+2.91 / 62.4%` | No |
| `CF_PULLBACK_CONTINUATION` | `BTCUSDT` | `FRAGILE_STRESS` | `44` | `31.82` | `1.071` | `+0.0514` | `120 / -0.1455` | `-0.0261 / -0.1212` | `7.764` | `+2.17 / 58.0%` | No |
| `CF_PULLBACK_CONTINUATION` | `ETHUSDT` | `NEGATIVE_EXPECTANCY` | `53` | `30.19` | `0.973` | `-0.0207` | `116 / -0.1804` | `-0.0776 / -0.1479` | `12.975` | `-1.92 / 43.2%` | No |
| `CF_RANGE_TRADING` | `BTCUSDT` | `NEGATIVE_EXPECTANCY` | `15` | `6.67` | `0.118` | `-0.9904` | `39 / -0.6749` | `-1.0982 / -1.2334` | `14.856` | `-14.93 / 0.0%` | No |
| `CF_RANGE_TRADING` | `ETHUSDT` | `NEGATIVE_EXPECTANCY` | `17` | `17.65` | `0.395` | `-0.5618` | `37 / -0.5816` | `-0.6284 / -0.7120` | `9.925` | `-9.60 / 4.1%` | No |
| `CF_VOL_EXPANSION` | `BTCUSDT` | `INSUFFICIENT_SAMPLE` | `13` | `15.38` | `0.024` | `-0.9212` | `32 / -0.0932` | `-0.9893 / -1.0725` | `11.976` | `-12.00 / 0.0%` | **`YES`** |
| `CF_VOL_EXPANSION` | `ETHUSDT` | `INSUFFICIENT_SAMPLE` | `11` | `0.00` | `0.000` | `-1.0336` | `29 / -0.6302` | `-1.0823 / -1.1418` | `11.369` | `-11.41 / 0.0%` | **`YES`** |
| `CF_MEAN_REVERSION` | `BTCUSDT` | `POSITIVE_BUT_INSUFFICIENT_SAMPLE` | `3` | `66.67` | `2.435` | `+0.5797` | `7 / +0.1875` | `+0.5016 / +0.4040` | `1.212` | `n<5` | No |
| `CF_MEAN_REVERSION` | `ETHUSDT` | `INSUFFICIENT_SAMPLE` | `3` | `0.00` | `0.000` | `-1.1022` | `6 / -0.6029` | `-1.1546 / -1.2212` | `3.307` | `n<5` | No |
| `CF_MTF_CONFLUENCE` | `BTCUSDT` | `INSUFFICIENT_SAMPLE` | `0` | `—` | `—` | `—` | `0 / —` | `—` | `0.0` | `n<5` | No |
| `CF_MTF_CONFLUENCE` | `ETHUSDT` | `INSUFFICIENT_SAMPLE` | `0` | `—` | `—` | `—` | `0 / —` | `—` | `0.0` | `n<5` | No |

## 4. All 10 Strategies — Live `SHADOW` Snapshot (`n=8` Resolved)

| Strategy | Shadow W/L/BE | Shadow WR% | Shadow Net Exp R | Overall Honest Classification |
|---|---|---|---|---|
| `CF_VOL_EXPANSION` | `3 / 1 / 0` | `75.0%` | `+1.4857R` | `INSUFFICIENT_SAMPLE` *(backtest sharply negative + degradation warning!)* |
| `CF_MOMENTUM` | `2 / 0 / 0` | `100.0%` | `+1.7690R` | `NEGATIVE_EXPECTANCY` / `FRAGILE_STRESS` (`BTC -0.10R`, `ETH wf=-0.12R`) |
| `CF_MTF_CONFLUENCE` | `0 / 2 / 0` | `0.0%` | `-1.0201R` | `INSUFFICIENT_SAMPLE` (backtest needs MTF data; shadow `0/2`) |
| `CF_TREND_FOLLOWING`, `CF_RANGE_TRADING`, `CF_BREAKOUT_RETEST` | `0 / 0 / 0` | `—` | `—` | `NEGATIVE_EXPECTANCY` / `FRAGILE_STRESS` |
| `CF_PULLBACK_CONTINUATION` | `0 / 0 / 0` | `—` | `—` | `NEGATIVE_EXPECTANCY` / `FRAGILE_STRESS` |
| `CF_MEAN_REVERSION` | `0 / 0 / 0` | `—` | `—` | `POSITIVE_BUT_INSUFFICIENT_SAMPLE` (`n=3` BTC) |
| `CF_FUNDING_BASIS_MEAN_REV`, `CF_ORDERFLOW_CONFIRMATION` | `0 / 0 / 0` | `—` | `—` | `NOT_TESTED_NEEDS_DERIVATIVES` |

> **Key Honest Insight:** `CF_VOL_EXPANSION` looks profitable in 4 live shadow trades (`3W/1L`, `+1.49R`), **yet over `4,500` H1 bars it lost `-0.92R` to `-1.03R` per trade with `0%` Monte Carlo positive odds and triggered degradation warnings on both `BTCUSDT` and `ETHUSDT`!** This is exactly why real backtesting overrides small live winning streaks.

## 5. Final Verdict

- **IMPLEMENTED:** 8-class strategy status taxonomy, strategy leaderboard separating SHADOW vs historical OOS, tightened `VALIDATED_OOS` gate requiring `wf_exp > 0` and `DD <= 10R`, degradation detector, regime-conditioned breakdown.
- **VERIFIED:** `4,500`-bar `BTC/ETH` validation (`16/16` complete), reclassification of `2` single-tail false positives (`0/50 VALIDATED_OOS`), unit tests (`28 passed`).
- **PARTIALLY VERIFIED:** `BNBUSDT`, `SOLUSDT`, and `XRPUSDT` `4,500`-bar archives exist in DuckDB, **but** their `4,500`-bar backtest validation runs were stopped early after HTTP timeout and remain on Dec 22 `1,000`-bar results (`30` total unfinished symbol runs).
- **FAILED:** **Every tested OHLCV strategy failed robust multi-fold OOS profitability (`0/50 VALIDATED_OOS`, `7` `NEGATIVE_EXPECTANCY`, `3` `FRAGILE_STRESS`).**
- **NOT TESTED:** `BNBUSDT/SOLUSDT/XRPUSDT` `4,500`-bar validation execution; historical derivatives/order-flow backtests (`CF_FUNDING_BASIS_MEAN_REV`, `CF_ORDERFLOW_CONFIRMATION`).
- **NOT READY FOR DEMO / LIVE:** No strategy is validated for positive expectancy after costs.

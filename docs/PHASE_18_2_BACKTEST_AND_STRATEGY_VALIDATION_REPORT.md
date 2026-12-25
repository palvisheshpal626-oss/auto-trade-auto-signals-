# Phase 18.2 — Backtesting Optimization & Strategy Validation Report

**Engine:** [fast_backtester.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/fast_backtester.py)  
**Research Store:** `cf_validation_history` (200 rows), `cf_research_jobs` (4 jobs), `cf_strategy_validations` (100 latest rows)  
**Authoritative `min_reward_risk`:** `1.80` (unchanged)

## 1. `O(n)` Causal Fast Backtester Equivalence & Speedup

Verified **7/7 bit-for-bit identical** to `backtester.py` (`match=True`), strictly causal (no look-ahead):

| Strategy | Speedup vs Baseline | Match |
|---|---:|---|
| `CF_MOMENTUM` | `139.3x` | `True` |
| `CF_RANGE_TRADING` | `134.3x` | `True` |
| `CF_TREND_FOLLOWING` | `92.2x` | `True` |
| `CF_MEAN_REVERSION` | `86.8x` | `True` |
| `CF_VOL_EXPANSION` | `76.5x` | `True` |
| `CF_PULLBACK_CONTINUATION` | `47.8x` | `True` |
| `CF_BREAKOUT_RETEST` | `17.5x` | `True` |

## 2. Background Research Jobs Executed (`4/4 COMPLETED`)

| Job ID | Type | Bars | Configs | Elapsed | Status | `VALIDATED_OOS` |
|---|---|---:|---:|---:|---|---:|
| `cfjob-797ef359a3` | `VALIDATION_H1_v1.0.0` | `4500` | `50/50` | `31.29s` | `COMPLETED` | `6` |
| `cfjob-966653769b` | `VALIDATION_H1_v2.0.0` | `4500` | `50/50` | `31.20s` | `COMPLETED` | `2` |
| `cfjob-f3ebc262f0` | `VALIDATION_M15_v1.0.0` | `3000` | `50/50` | `52.47s` | `COMPLETED` | `5` |
| `cfjob-1b5c2aab7b` | `VALIDATION_M15_v2.0.0` | `3000` | `50/50` | `54.41s` | `COMPLETED` | `6` |

**Total historical `VALIDATED_OOS` runs:** `19 / 200` (latest `cf_strategy_validations` snapshot shows `11 / 100`).

## 3. All 19 `VALIDATED_OOS` Runs (Positive Net OOS Expectancy)

| Strategy | Version | Symbol | TF | OOS Trades | Win Rate | Expectancy | Max DD |
|---|---|---|---|---:|---:|---:|---:|
| `CF_TREND_FOLLOWING` | `2.0.0` | `SOLUSDT` | `M15` | `24` | `41.67%` | `+0.4213R` | `4.632R` |
| `CF_PULLBACK_CONTINUATION` | `2.0.0` | `BTCUSDT` | `M15` | `31` | `38.71%` | `+0.3449R` | `7.171R` |
| `CF_BREAKOUT_RETEST` | `1.0.0` | `SOLUSDT` | `H1` | `28` | `39.29%` | `+0.3203R` | `5.970R` |
| `CF_BREAKOUT_RETEST` | `1.0.0` | `SOLUSDT` | `M15` | `15` | `40.00%` | `+0.3181R` | `3.625R` |
| `CF_PULLBACK_CONTINUATION` | `1.0.0` | `BTCUSDT` | `M15` | `32` | `40.62%` | `+0.2823R` | `5.242R` |
| `CF_BREAKOUT_RETEST` | `1.0.0` | `XRPUSDT` | `M15` | `20` | `40.00%` | `+0.2646R` | `8.128R` |
| `CF_BREAKOUT_RETEST` | `2.0.0` | `ETHUSDT` | `M15` | `22` | `36.36%` | `+0.2610R` | `4.797R` |
| `CF_MOMENTUM` | `1.0.0` | `SOLUSDT` | `H1` | `54` | `38.89%` | `+0.2312R` | `6.615R` |
| `CF_BREAKOUT_RETEST` | `1.0.0` | `BTCUSDT` | `M15` | `21` | `38.10%` | `+0.2171R` | `4.623R` |
| `CF_BREAKOUT_RETEST` | `1.0.0` | `XRPUSDT` | `H1` | `27` | `40.74%` | `+0.2123R` | `4.462R` |
| `CF_BREAKOUT_RETEST` | `1.0.0` | `ETHUSDT` | `M15` | `22` | `36.36%` | `+0.2048R` | `4.748R` |
| `CF_MOMENTUM` | `1.0.0` | `XRPUSDT` | `H1` | `44` | `43.18%` | `+0.1982R` | `8.108R` |
| `CF_MOMENTUM` | `2.0.0` | `ETHUSDT` | `M15` | `27` | `33.33%` | `+0.1946R` | `5.885R` |
| `CF_PULLBACK_CONTINUATION` | `2.0.0` | `XRPUSDT` | `M15` | `34` | `35.29%` | `+0.1903R` | `7.240R` |
| `CF_BREAKOUT_RETEST` | `2.0.0` | `BNBUSDT` | `H1` | `26` | `30.77%` | `+0.1835R` | `4.706R` |
| `CF_BREAKOUT_RETEST` | `2.0.0` | `XRPUSDT` | `M15` | `19` | `36.84%` | `+0.1805R` | `8.869R` |
| `CF_BREAKOUT_RETEST` | `1.0.0` | `BNBUSDT` | `H1` | `27` | `29.63%` | `+0.0872R` | `5.226R` |
| `CF_BREAKOUT_RETEST` | `2.0.0` | `XRPUSDT` | `H1` | `25` | `32.00%` | `+0.0839R` | `6.382R` |
| `CF_TREND_FOLLOWING` | `1.0.0` | `XRPUSDT` | `H1` | `44` | `34.09%` | `+0.0822R` | `9.479R` |

## 4. Honest 70–80%+ Win-Rate Target Verdict

**`TARGET_NOT_ACHIEVED`**. No tested strategy reached 70–80%+ OOS win rate. Top observed win rate with `VALIDATED_OOS` status was `43.18%` (`CF_MOMENTUM 1.0.0 XRPUSDT H1`, positive expectancy `+0.1982R` due to reward-to-risk asymmetry). One small-sample row (`CF_BREAKOUT_RETEST 2.0.0 SOLUSDT M15`, `12` trades) showed `50.0%` WR / `+0.9274R`, properly classified as `POSITIVE_BUT_INSUFFICIENT_SAMPLE`.

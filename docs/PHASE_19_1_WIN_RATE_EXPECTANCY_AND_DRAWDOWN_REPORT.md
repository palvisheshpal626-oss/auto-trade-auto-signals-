# Phase 19.1 — Win-Rate, Expectancy & Drawdown Report

**Run ID:** `p191-20261223073808` | **Dataset:** `duckdb-exp-4b93ab118cc85666` (`252,869` bars)  
**Authoritative `min_reward_risk`:** `1.80` (unchanged)

## 1. 70–80%+ Win-Rate Target Verdict: **`TARGET_NOT_ACHIEVED`**

| Win-Rate Band | Configs (`n >= 15`) | Validated | Total OOS Trades | Avg Net Exp R | Avg Max DD R |
|---|---:|---:|---:|---:|---:|
| `BELOW_40` | `158` | `13` | `10,053` | `-0.1962R` | `21.753R` |
| `40_TO_50` | `4` | `4` | `111` | **`+0.2503R`** | **`6.786R`** |
| `50_TO_60` | `0` | `0` | `0` | `—` | `—` |
| `60_TO_70` | `0` | `0` | `0` | `—` | `—` |
| `70_TO_80` | `0` | `0` | `0` | `—` | `—` |
| `ABOVE_80` | `0` | `0` | `0` | `—` | `—` |

- **Highest Validated Win Rate:** `42.86%` (`CF_MOMENTUM v1.0.0 ETHUSDT H4`, `35` OOS trades, `+0.2389R`).
- **Highest Validated Expectancy:** `+0.2961R` (`CF_VOL_EXPANSION v1.0.0 XRPUSDT M15`, `22` OOS trades, `40.91%` WR).
- **Strongest Multi-Stage Candidate (`STRONGER_OOS_50PLUS`):** `CF_TREND_FOLLOWING v1.0.0 SOLUSDT H1` (`79` OOS trades, `35.44%` WR, `+0.0683R`, PF `1.106`, `1.5x` stress `+0.0071R`, untouched holdout `96` trades `+0.0072R`).

## 2. Block-Bootstrap Monte Carlo Drawdown (`CF_TREND_FOLLOWING v1.0.0 SOLUSDT H1`)

- Simulations: `400` (`block_size = 3`, preserving local trade dependence)
- Observed Max DD: `10.02R` | Observed Worst Losing Streak: `5`
- Simulated Median Max DD: `12.226R` | Simulated 95th-Percentile Max DD: `24.048R`
- Simulated 95th-Percentile Losing Streak: `13`

Monte Carlo figures are simulations, not guaranteed future outcomes.

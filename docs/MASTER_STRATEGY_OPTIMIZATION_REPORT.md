# MASTER STRATEGY OPTIMIZATION REPORT

**Generated:** 2026-12-23 UTC  
**Safety Status:** `auto_promotion_applied = false` | `min_reward_risk = 1.80` (unchanged)

## 1. Live Forward Strategy Attribution (`n=190` Settled `M15` Signals)

- **Best live `M15` performer:** `CF_ORDERFLOW_CONFIRMATION` (`n=18`, `50.00%` WR, **`+0.2740R` exp**, `PF 1.878`, `total +4.9317R`, `maxDD 2.6241R`) — *small sample, requires independent forward validation before promotion.*
- **Near breakeven:** `CF_PULLBACK_CONTINUATION` (`n=35`, `45.71%` WR, `-0.0225R` exp, `PF 0.951`).
- **Worst live `M15` drags:**
  - `CF_MOMENTUM` (`n=25`): `28.00%` WR, **`-0.4310R` exp**, `PF 0.341`, **`total -10.7741R`**.
  - `CF_TREND_FOLLOWING` (`n=63`): `42.86%` WR, `-0.1551R` exp, `PF 0.692`, `total -9.7690R`.
  - `CF_MTF_CONFLUENCE` (`n=38`): `36.84%` WR, `-0.2283R` exp, `PF 0.644`, `total -8.6750R`.

## 2. Historical `2.0x`-Cost Robust Benchmark (Prior Verified `p201-20261223145113`)

- Best `2.0x`-cost robust configuration remains **`CF_PULLBACK_CONTINUATION BASE BNBUSDT D1`** (`n=23`, `56.52%` WR, `1x +0.8445R`, `2x +0.7094R`, `PF 3.016`, `DD 2.461R`).
- **`M15` cost drag (`0.2515R`) is `3.1x` worse than `D1` (`0.0803R`)** — structural reason why `M15` strategies bleed negative expectancy under VIP0 taker fees + slippage.

## 3. Optimization Verdict — `TARGET_NOT_ACHIEVED`

No strategy configuration has passed both independent holdout validation **and** live forward sample floors (`30` clusters / `60` promotion) required for automatic promotion.

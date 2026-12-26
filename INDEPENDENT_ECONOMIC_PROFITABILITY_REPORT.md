# Independent Economic Profitability Report

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Baseline commit:** `86f29c5`
- **Final Verdict:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**
- **Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`, `execution_allowed=false`.

## Executive Summary

- Historical `p43_settlement_ledger` (`n=190`): **`40.0%`** net win rate (`76/190` positive `net_r_1x`), **`-29.5269 R`**, **`PF = 0.7079`**.
- Chronological 60/40 purged/embargoed OOS tournament (`62` configs, `5` symbols × `3` TFs × `5` strategies): **`30/62`** survive `2×` (`20 bps`) cost with positive mean return; **`3/62`** meet `HISTORICALLY_PROMISING` (`mean > 0`, `PF >= 1.50`, `trades >= 30` @ `20 bps`).
- **Why still `WAIT`:** 10,000-run block-bootstrap Monte Carlo on the top cumulative OOS candidate (`ETHUSDT_H1_DONCHIAN_BREAKOUT_20@20bps`) shows **`prob_dd_ge_10pct = 0.9973`** (`99.73%`) and **`prob_negative_expectancy = 0.0713`** (`7.13%`), violating the `<=10%` max-drawdown gate. Prospective `C01`–`C06` campaigns have **`0` closed settlements** (`14` `PENDING_MATURITY`).

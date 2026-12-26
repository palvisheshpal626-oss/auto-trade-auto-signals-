# Updated Real-Signal Readiness Summary

**Generated UTC:** `2026-12-26T06:05:41.209479+00:00`  
**Baseline Commit:** `e09b79d` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (exploratory leads require prospective multi-regime validation before promotion)

- **Overall Verdict:** **`LEVEL 2: SHADOW_RESEARCH_SIGNALS`** | **`NO_VALIDATED_CHAMPION`** | **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`**.
- **Concrete Progress Made:**
  1. Pinpointed exact `TIME_EXIT` failure cause: **`9.6674 R` cost drag** killed a **`+8.6166 R` gross winner (`PF 1.9889`)** into `-1.0508 R` net (`PF 0.9248`); `SHORT` PF was `2.3339` vs `LONG` PF `0.7425`.
  2. Discovered **`14 / 84`** exploratory multi-TF strategy pairs surviving **20 bps** cost + `n>=30` + `WR>=50%` (regime caveat: prospective multi-regime validation required).
  3. Discovered **`H1 ETHUSDT LightGBM`** exploratory lead (`OOS AUC=0.5508`, `Brier=0.2471`, **`+40.29 bps` net at 10 bps**).
  4. Verified **live Binance USD-M `MIN_NOTIONAL`**: `BTCUSDT` = `50 USDT` (feasible at `100 USDT`), `ETHUSDT` = `20 USDT` (`50 USDT`), and 6 major alts = `5 USDT` (**feasible at `10–25 USDT`**!).

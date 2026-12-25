# Phase 34 Risk of Ruin

**Engine Version:** `cf-indep-validation-v34.0.0`
**Generated (UTC):** `2026-12-25T12:54:15.089091+00:00`
**Dataset Hash:** `57fe094b231b84baffe85651c11ec4b8c04855d6ad7188e840ce2facdb8d5c3c`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (real closed H1 candles, `2025-04-07` to `2026-12-25`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Validation Verdict:** **`ZERO_VALIDATED_STRATEGIES`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 35:** Not started automatically.


At `1%` fixed fractional risk per trade, `3.30%` of moving-block bootstrap paths hit `>= 30%` drawdown. Consecutive loss stress:

| Consecutive Losses | Remaining Equity (1% risk) | Drawdown % |
| :--- | ---: | ---: |
| `3_losses` | 0.9703 | 2.97% |
| `5_losses` | 0.9510 | 4.90% |
| `10_losses` | 0.9044 | 9.56% |
| `15_losses` | 0.8601 | 13.99% |
| `20_losses` | 0.8179 | 18.21% |

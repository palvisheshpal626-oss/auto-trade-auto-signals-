# Phase 34 Monte Carlo Results

**Engine Version:** `cf-indep-validation-v34.0.0`
**Generated (UTC):** `2026-12-25T12:54:15.089091+00:00`
**Dataset Hash:** `57fe094b231b84baffe85651c11ec4b8c04855d6ad7188e840ce2facdb8d5c3c`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (real closed H1 candles, `2025-04-07` to `2026-12-25`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Validation Verdict:** **`ZERO_VALIDATED_STRATEGIES`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 35:** Not started automatically.


Moving-block bootstrap (`5000` scenarios, `block_size=5`, `seed=42`, `$500.0` initial, `1%` risk) on `RSI_MEAN_REVERSION_SHORT` OOS (`n=310`):
- Terminal equity `p05 / p50 / p95`: `$424.71 / $596.22 / $842.89`
- Max drawdown `p50 / p95`: `15.49% / 28.23%`
- Prob terminal loss: `19.22%`
- Prob ruin (`>= 30% DD`): `3.30%`

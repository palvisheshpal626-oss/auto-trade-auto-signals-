# Phase 34 Parameter Stability

**Engine Version:** `cf-indep-validation-v34.0.0`
**Generated (UTC):** `2026-12-25T12:54:15.089091+00:00`
**Dataset Hash:** `57fe094b231b84baffe85651c11ec4b8c04855d6ad7188e840ce2facdb8d5c3c`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (real closed H1 candles, `2025-04-07` to `2026-12-25`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Validation Verdict:** **`ZERO_VALIDATED_STRATEGIES`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 35:** Not started automatically.


`EMA_TREND_LONG` lookback perturbation (`-20%` to `+20%`):

| Param Multiplier | Trades | Win Rate | Mean R | Profit Factor |
| ---: | ---: | ---: | ---: | ---: |
| `0.8x` | 1091 | 0.4097 | -0.0422 | 0.9244 |
| `0.9x` | 974 | 0.4168 | -0.0493 | 0.9107 |
| `1.0x` | 889 | 0.4004 | -0.0746 | 0.8684 |
| `1.1x` | 827 | 0.3978 | -0.0724 | 0.8736 |
| `1.2x` | 765 | 0.3882 | -0.12 | 0.7964 |

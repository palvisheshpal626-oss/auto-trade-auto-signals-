# Phase 06 — Multi-Timeframe Regimes
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


- `classify_market_regime` operates per closed timeframe using Phase 04 `as_of_sync_candles` upstream, ensuring higher-timeframe developing candles never leak into lower-timeframe regime classifications.
- Live 5-major H1 scan snapshot:
| Symbol | Primary Regime | Direction | Structure | Volatility | Derivatives | ER20 | CHOP14 | ADX14 | ATR% | Vol Pctile | HMM State (max p) | ADWIN Drift | Uncertain Reasons |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `BTCUSDT` | `STRONG_TREND_UP` | `STRONG_BULLISH_TREND` | `RANGE_BOUND` | `NORMAL_VOL` | `NEUTRAL_FUNDING` | 0.3206 | 55.58 | 35.30 | 0.9308% | 49.75 | `MID_VOL_STATE` (0.8584) | 0 | `[]` |
| `ETHUSDT` | `TREND_UP` | `BULLISH_TREND` | `RANGE_BOUND` | `LOW_VOL` | `NEUTRAL_FUNDING` | 0.0734 | 44.18 | 20.76 | 0.9849% | 23.62 | `HIGH_VOL_STATE` (1.0000) | 0 | `[]` |
| `SOLUSDT` | `TREND_UP` | `BULLISH_TREND` | `RANGE_BOUND` | `LOW_VOL` | `NEUTRAL_FUNDING` | 0.2872 | 49.45 | 23.05 | 0.9700% | 30.65 | `MID_VOL_STATE` (0.5308) | 0 | `LOW_POSTERIOR_CONFIDENCE` |
| `BNBUSDT` | `TREND_UP` | `BULLISH_TREND` | `RANGE_BOUND` | `LOW_VOL` | `NEUTRAL_FUNDING` | 0.1644 | 46.52 | 22.81 | 0.7240% | 32.66 | `HIGH_VOL_STATE` (1.0000) | 0 | `[]` |
| `XRPUSDT` | `STRONG_TREND_UP` | `STRONG_BULLISH_TREND` | `RANGE_BOUND` | `ELEVATED_VOL` | `NEUTRAL_FUNDING` | 0.2241 | 55.88 | 36.21 | 1.0290% | 69.85 | `MID_VOL_STATE` (0.6995) | 0 | `[]` |

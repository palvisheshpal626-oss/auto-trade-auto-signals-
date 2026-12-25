# Phase 34 Regression Tests

**Engine Version:** `cf-indep-validation-v34.0.0`
**Generated (UTC):** `2026-12-25T12:54:15.089091+00:00`
**Dataset Hash:** `57fe094b231b84baffe85651c11ec4b8c04855d6ad7188e840ce2facdb8d5c3c`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (real closed H1 candles, `2025-04-07` to `2026-12-25`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Validation Verdict:** **`ZERO_VALIDATED_STRATEGIES`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 35:** Not started automatically.


New deterministic suite: `backend/tests/test_phase34_independent_validation.py` (`3 passed in 1.25s`: config freezing hash, outcome classification, causal bar simulator, intrabar SL-first vs TP-first ambiguity, reproducible moving-block bootstrap MC, DSR, WFE zero-denominator guard, mandatory certification gates, profit concentration, and MOTI summary).

Full backend `pytest tests/ -q` regression: **`364 passed, 2 failed, 464 warnings in 215.46s`**. The 2 failures were transient external network timeouts in live HTTP probe tests (`test_data_intelligence.py::test_live_provider_probes_and_dashboard_summary` and `test_multi_market_intelligence.py::test_live_readonly_public_providers`, `httpcore.ReadTimeout`); zero Phase 01–34 logic tests failed.

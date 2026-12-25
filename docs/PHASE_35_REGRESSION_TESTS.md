# Phase 35 Regression Tests

**Engine Version:** `cf-prospective-learning-v35.0.0`
**Generated (UTC):** `2026-12-25T13:07:54.187819+00:00`
**Dataset Hash:** `1ad0cc04d796c5dab5abd9da7d6c38ae5b95d7ef282a89a231393175fa23eed0` (`14,958` closed `BTCUSDT H1` rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Improvement Status:** **`NO_VERIFIED_IMPROVEMENT`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 36:** Not started automatically.


New deterministic suite: `backend/tests/test_phase35_prospective_learning.py` (`2 passed in 1.53s`: immutable prediction registry, delayed-feedback & exactly-once queue, duplicate blocking, PSI drift, loss attribution, strategy health, promotion governance, and MOTI summary).

Full backend `pytest tests/ -q` regression: **`367 passed, 1 failed, 647 warnings in 538.96s`**. The 1 failure was a transient external network `ConnectTimeout` in `test_multi_market_intelligence.py::test_live_readonly_public_providers`; zero Phase 01–35 logic tests failed.

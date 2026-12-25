# Phase 35 Delayed Learning

**Engine Version:** `cf-prospective-learning-v35.0.0`
**Generated (UTC):** `2026-12-25T13:07:54.187819+00:00`
**Dataset Hash:** `1ad0cc04d796c5dab5abd9da7d6c38ae5b95d7ef282a89a231393175fa23eed0` (`14,958` closed `BTCUSDT H1` rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Improvement Status:** **`NO_VERIFIED_IMPROVEMENT`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 36:** Not started automatically.


`enqueue_learning_event` strictly enforces `outcome_available_ms <= now_ms` before assigning `LEARNING_ELIGIBLE`; future-dated outcomes remain `LEARNING_PENDING`.

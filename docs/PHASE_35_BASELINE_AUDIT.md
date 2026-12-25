# Phase 35 Baseline Audit

**Engine Version:** `cf-prospective-learning-v35.0.0`
**Generated (UTC):** `2026-12-25T13:07:54.187819+00:00`
**Dataset Hash:** `1ad0cc04d796c5dab5abd9da7d6c38ae5b95d7ef282a89a231393175fa23eed0` (`14,958` closed `BTCUSDT H1` rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Improvement Status:** **`NO_VERIFIED_IMPROVEMENT`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 36:** Not started automatically.


Live SQLite audit (`118` tables) + DuckDB `BTCUSDT H1` (`14,958` rows). Previous Phase 34 verdict: `ZERO_VALIDATED_STRATEGIES` (`0/8` passed). Phase 33 remains absent (`0` reports).

| SQLite Table | Row Count |
| :--- | ---: |
| `cf_signals` | 2253 |
| `cf_expired_signal_settlements` | 190 |
| `cf_learning_events` | 1 |
| `cf_river_feedback_queue` | 0 |
| `cf_loss_reflexions` | 108 |
| `cf_prospective_campaigns` | 1 |
| `cf_prospective_events` | 1 |
| `cf_prospective_settlement_ledger` | 0 |
| `m21_learning_events` | 9594 |
| `m21_shadow_outcomes` | 4774 |
| `m21_drift_reports` | 4 |
| `cf_scan_cycles` | 192 |
| `cf_coverage_symbols` | 455 |
| `cf_universe_screen` | 517 |
| `expired_minus_cf_learning` | 189 |

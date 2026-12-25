# Phase 35 Drift Monitoring

**Engine Version:** `cf-prospective-learning-v35.0.0`
**Generated (UTC):** `2026-12-25T13:07:54.187819+00:00`
**Dataset Hash:** `1ad0cc04d796c5dab5abd9da7d6c38ae5b95d7ef282a89a231393175fa23eed0` (`14,958` closed `BTCUSDT H1` rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Improvement Status:** **`NO_VERIFIED_IMPROVEMENT`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 36:** Not started automatically.


PSI drift check across all `23` Phase 32 causal features (first half vs second half `BTCUSDT H1`). Significant drift (`>= 0.25`): **`0`**.

ADWIN online error-stream alerts: `LONG=13`, `SHORT=14`.

| Feature | PSI (Half 1 vs Half 2) | Drift Status |
| :--- | ---: | :--- |
| `ret_1` | 0.00651 | `STABLE` |
| `ret_3` | 0.00625 | `STABLE` |
| `ret_6` | 0.01006 | `STABLE` |
| `ret_12` | 0.00584 | `STABLE` |
| `ret_24` | 0.01809 | `STABLE` |
| `body_ratio` | 0.00399 | `STABLE` |
| `upper_wick_ratio` | 0.00908 | `STABLE` |
| `lower_wick_ratio` | 0.00475 | `STABLE` |
| `hl_range_pct` | 0.02383 | `STABLE` |
| `ema_gap_12_26` | 0.01774 | `STABLE` |
| `ema_gap_26_72` | 0.02828 | `STABLE` |
| `rsi_14` | 0.01015 | `STABLE` |
| `vol_realized_24` | 0.03095 | `STABLE` |
| `vol_realized_72` | 0.04445 | `STABLE` |
| `vol_ratio_24_72` | 0.0181 | `STABLE` |
| `atr_pct_14` | 0.05679 | `STABLE` |
| `rel_volume_24` | 0.00135 | `STABLE` |
| `taker_buy_ratio` | 0.00699 | `STABLE` |
| `zscore_close_24` | 0.00658 | `STABLE` |
| `zscore_close_72` | 0.02401 | `STABLE` |
| `btc_ret_1` | 0.00651 | `STABLE` |
| `btc_ret_24` | 0.01809 | `STABLE` |
| `rel_strength_vs_btc_24` | 0.0 | `STABLE` |

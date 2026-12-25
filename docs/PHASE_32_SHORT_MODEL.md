# Phase 32 Specialized SHORT Model

**Engine Version:** `cf-directional-ml-v32.0.0`
**Generated (UTC):** `2026-12-25T12:44:32.079393+00:00`
**Dataset Hash:** `1fce5c93688fe172f9ea899a7d683e5bf9d5cb833177c6dff37c0e86e78f87ef`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (`74,653` pooled closed H1 rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Win-Rate Milestones:** **`TARGET_NOT_ACHIEVED`** | **Phase 33:** Not started automatically.


Purged walk-forward SHORT results (`n_eval=26,896`, 24h horizon, 12 bps cost). Note: `logreg` achieved `ROC-AUC=0.5386`, `BSS=+0.00186`, `WR=0.5430`, `PF=1.0720` — positive in this window but fold variance remains high and NO auto-promotion is applied.

| Model | n_eval | ROC-AUC | PR-AUC | Brier | BSS | LogLoss | Coverage | Econ WR (95% CI) | Mean Net Ret | PF | Max DD |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: |
| `base_rate` | 26896 | 0.4723 | 0.4782 | 0.2513 | 0.00441 | 0.69575 | 0.0 | n/a | n/a | n/a | 0.0 |
| `logreg` | 26896 | 0.5386 | 0.5246 | 0.25194 | 0.00186 | 0.69756 | 0.1967 | 0.5430 (0.5295–0.5564) | 0.000939 | 1.0720 | 25.70155 |
| `hgb` | 26896 | 0.5109 | 0.5088 | 0.25647 | -0.0161 | 0.70689 | 0.288 | 0.5152 (0.5040–0.5263) | 0.000538 | 1.0416 | 25.16272 |
| `lgb` | 26896 | 0.5128 | 0.5095 | 0.25541 | -0.0119 | 0.70447 | 0.2811 | 0.5138 (0.5026–0.5251) | 0.000490 | 1.0382 | 24.87333 |
| `xgb` | 26896 | 0.5114 | 0.5072 | 0.2561 | -0.01463 | 0.70605 | 0.2795 | 0.5103 (0.4990–0.5216) | 0.000004 | 1.0003 | 28.31881 |
| `ensemble` | 26896 | 0.5187 | 0.5122 | 0.25395 | -0.00611 | 0.70139 | 0.2494 | 0.5199 (0.5079–0.5318) | 0.000360 | 1.0269 | 26.33694 |

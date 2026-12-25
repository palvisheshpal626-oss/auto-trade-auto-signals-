# Phase 32 Specialist Comparison

**Engine Version:** `cf-directional-ml-v32.0.0`
**Generated (UTC):** `2026-12-25T12:44:32.079393+00:00`
**Dataset Hash:** `1fce5c93688fe172f9ea899a7d683e5bf9d5cb833177c6dff37c0e86e78f87ef`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (`74,653` pooled closed H1 rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Win-Rate Milestones:** **`TARGET_NOT_ACHIEVED`** | **Phase 33:** Not started automatically.


LONG vs SHORT specialized models evaluated separately on identical folds. Linear `logreg` outperformed `hgb`, `lgb`, and `xgb` on both sides.

### LONG
| Model | n_eval | ROC-AUC | PR-AUC | Brier | BSS | LogLoss | Coverage | Econ WR (95% CI) | Mean Net Ret | PF | Max DD |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: |
| `base_rate` | 26896 | 0.4825 | 0.4522 | 0.24894 | 0.00477 | 0.69103 | 0.25 | 0.4781 (0.4662–0.4901) | -0.000608 | 0.9486 | 18.94099 |
| `logreg` | 26896 | 0.5322 | 0.4766 | 0.24993 | 0.00083 | 0.69337 | 0.4161 | 0.4891 (0.4798–0.4983) | -0.000349 | 0.9683 | 32.74111 |
| `hgb` | 26896 | 0.504 | 0.4705 | 0.25363 | -0.01396 | 0.70069 | 0.4038 | 0.4520 (0.4426–0.4614) | -0.001473 | 0.8755 | 32.93669 |
| `lgb` | 26896 | 0.4998 | 0.4659 | 0.25343 | -0.01318 | 0.70014 | 0.3924 | 0.4476 (0.4381–0.4571) | -0.001561 | 0.8682 | 32.76084 |
| `xgb` | 26896 | 0.5006 | 0.4654 | 0.25384 | -0.01479 | 0.70109 | 0.3951 | 0.4550 (0.4455–0.4645) | -0.001020 | 0.9102 | 29.80989 |
| `ensemble` | 26896 | 0.5074 | 0.4709 | 0.25179 | -0.0066 | 0.69681 | 0.392 | 0.4591 (0.4496–0.4686) | -0.000865 | 0.9237 | 29.98264 |

### SHORT
| Model | n_eval | ROC-AUC | PR-AUC | Brier | BSS | LogLoss | Coverage | Econ WR (95% CI) | Mean Net Ret | PF | Max DD |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: |
| `base_rate` | 26896 | 0.4723 | 0.4782 | 0.2513 | 0.00441 | 0.69575 | 0.0 | n/a | n/a | n/a | 0.0 |
| `logreg` | 26896 | 0.5386 | 0.5246 | 0.25194 | 0.00186 | 0.69756 | 0.1967 | 0.5430 (0.5295–0.5564) | 0.000939 | 1.0720 | 25.70155 |
| `hgb` | 26896 | 0.5109 | 0.5088 | 0.25647 | -0.0161 | 0.70689 | 0.288 | 0.5152 (0.5040–0.5263) | 0.000538 | 1.0416 | 25.16272 |
| `lgb` | 26896 | 0.5128 | 0.5095 | 0.25541 | -0.0119 | 0.70447 | 0.2811 | 0.5138 (0.5026–0.5251) | 0.000490 | 1.0382 | 24.87333 |
| `xgb` | 26896 | 0.5114 | 0.5072 | 0.2561 | -0.01463 | 0.70605 | 0.2795 | 0.5103 (0.4990–0.5216) | 0.000004 | 1.0003 | 28.31881 |
| `ensemble` | 26896 | 0.5187 | 0.5122 | 0.25395 | -0.00611 | 0.70139 | 0.2494 | 0.5199 (0.5079–0.5318) | 0.000360 | 1.0269 | 26.33694 |

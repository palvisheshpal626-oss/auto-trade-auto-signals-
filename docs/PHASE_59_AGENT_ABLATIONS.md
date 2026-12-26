# Phase 59 — Matched Multi-Agent Consensus Ablations

**Generated UTC:** `2026-12-26T05:31:56.488837+00:00`  
**Acceptance ID:** `p59acc-47ddd0e2eed1`  
**SQLite `PRAGMA quick_check`:** `ok` (`p43_settlement_ledger=190`, `p35_immutable_predictions=5`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.8`, `execution_allowed=False`  
**Overall Verdict:** **`NO_VALIDATED_CHAMPION`** | **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (`passed=30`, `failed=9`)

| Experiment | OOS AUC | Selected N | Top-20% Gross bps | Top-20% Net bps (10bps) | Qualified |
| --- | ---: | ---: | ---: | ---: | --- |
| `A_technical_agents_only` | 0.5436 | 898 | -19.06 | -29.06 | `False` |
| `B_institutional_proxy_agents_only` | 0.5097 | 898 | -8.12 | -18.12 | `False` |
| `C_predictive_vol_agents_only` | 0.4922 | 898 | 32.9 | 22.9 | `False` |
| `D_equal_agent_consensus` | 0.5392 | 898 | -19.12 | -29.12 | `False` |
| `E_correlation_adjusted_consensus` | 0.5423 | 898 | -13.35 | -23.35 | `False` |
| `F_economic_veto_consensus` | 0.5423 | 575 | -4.24 | -14.24 | `False` |

`C_predictive_vol_agents_only` shows positive net bps (`+22.90`) but OOS AUC **`0.4922`** (below random `0.50`), so it is **not** promoted or treated as directional skill.

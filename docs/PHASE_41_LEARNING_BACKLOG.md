# Phase 41 — Expired Settlement Learning Backlog Reconciliation

**Generated (UTC):** `2026-12-26T02:40:33.507212+00:00`  
**Reconciliation Status:** **`RECONCILED_OK`** (`RESOLVED_VERIFIED`)  
**Total `cf_expired_signal_settlements`:** `190`  
**Legacy `cf_learning_events` Count:** `1`  
**Run #1 Inserted:** `190` | **Run #2 Inserted (Idempotency Check):** `0` | **Run #2 Already Present:** `190`  
**Unreconciled Remaining:** `0`  
**Historical Rows Deleted:** `0` | **Fabricated Features Created:** `0`

## Breakdown by Settlement Status & Honest Classification
| Settlement Status | Count | Phase 41 Classification |
|---|---|---|
| `MISSED_SL_LOSS` | 78 | `RESEARCH_ONLY` |
| `TIME_EXIT_LOSS` | 35 | `DATA_INSUFFICIENT` |
| `TIME_EXIT_PROFIT` | 30 | `DATA_INSUFFICIENT` |
| `MISSED_TP1_THEN_TIME_EXIT` | 29 | `RESEARCH_ONLY` |
| `MISSED_TP2_WIN` | 12 | `RESEARCH_ONLY` |
| `TIME_EXIT_FLAT` | 5 | `DATA_INSUFFICIENT` |
| `MISSED_TP1_THEN_SL` | 1 | `RESEARCH_ONLY` |

## Classification Rationale
- **`RESEARCH_ONLY` (120 rows):** All `MISSED_*` rows represent untriggered/expired fills and must never be blindly trained as realized trading losses.
- **`DATA_INSUFFICIENT` (70 rows):** All `TIME_EXIT_*` rows lack a matching immutable causal feature snapshot in `p35_immutable_predictions`. Rather than fabricating post-hoc features, they are durably quarantined as `DATA_INSUFFICIENT`.

## Safety Lock Verification
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`

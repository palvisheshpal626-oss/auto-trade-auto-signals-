# Phase 26 Final Acceptance Report

**Engine Version:** `cf-historical-replay-v26.0.0`
**Generated (UTC):** `2026-12-25T12:03:08.197335+00:00`
**DuckDB Candles:** **`430,423`** | **Duplicates:** **`0`** | **Invalid OHLC/Vol:** **`0`**
**Disk E: Free:** **`4.53 GB`** (quota guard `min_free_gb=2.0`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 27:** Not started automatically.


## Phase 26 Final Scorecard
| Component | Status | Evidence |
| --- | --- | --- |
| Data & Replay Engine | **`IMPLEMENTATION_COMPLETE`** | `historical_replay_engine.py` (`cf-historical-replay-v26.0.0`) |
| DuckDB Archive Integrity | **`RUNTIME_VERIFIED`** | `430,423` candles, `0` duplicates, `0` bad OHLC/vol |
| `data.binance.vision` | **`RUNTIME_VERIFIED`** | `HEAD HTTP 200` (bulk downloads quota-guarded: `4.53 GB` free) |
| Prefix Invariance | **`PASS`** | `EMA21`, `EMA55`, `RSI14` all invariant (`diff=0`) |
| Market Replay Isolation | **`PASS`** | `200/200` events replayed, `isolated_from_live=True` |
| Learning Curve (`LGB`) | **`RESEARCH_VALIDATED` (Not Promoted)** | `AUC 0.5186 → 0.5609`, `BSS -0.0703 → +0.00556` |
| Win-Rate Milestones (`60/70/80%`) | **`TARGET_NOT_ACHIEVED`** | Triple-barrier test WR `33.54%` |
| Real-Account Verdict | **`NOT_READY_FOR_LIVE`** | `live_trading_enabled=false`, `real_trading_authorized=false` |
| Electron Desktop UI | **`ELECTRON_VERIFICATION_PENDING`** | Visual acceptance pending |

Phase 27 has **not** been started automatically.

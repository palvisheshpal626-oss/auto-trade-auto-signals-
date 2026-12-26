# Final Manual Real-Account Signal Certification

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Baseline commit:** `f49a93c`
- **Snapshot captured:** `2026-12-26T12:44:22.550227+00:00`
- **Current Readiness Level:** **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`**
- **Final Verdict:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`CALIBRATED_PROBABILITY_UNAVAILABLE`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**
- **Safety Lock:** `shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false`.
- **GitHub safety:** Do NOT push while the remote repository remains `PUBLIC`. No Phase 61 created.

## Executive Summary

- Live autonomous runtime (`AITradingTerminal_ShadowSupervisor`) is **`Running`** (`PID=15712` / `17108` / `17144`), reaching **`heartbeat_id=20` (`cycle=21`)**, **`49` WS snapshots** (`245,534/245,534` parsed events persisted, `0` dropped, `0` duplicate, `0` gaps), **`207` Zstd Parquet files (`3.72 MB`)**, and `PRAGMA quick_check = ok`.
- **`virt-100usdt` (`C01` `ETHUSDT LONG` @ `1558.97`):** `equity = 100.372636`, `floating_pnl = +0.372636 USDT`, `open = 1`, `pending = 6`, `closed = 0`, `reserved_risk = 0.999753 USDT`, `broker_pnl_delta = 0.0`.
- **Why NOT `LEVEL 5 — MANUAL_SIGNAL_CERTIFIED`:** `p43_settlement_ledger` (`n=190`) is `40.00%` WR / `PF 0.7079` (`-29.5269 R`); all 5 purged chronological calibration methods returned `BSS < 0`; 10k block-bootstrap Monte Carlo on top OOS candidate showed `prob_dd_ge_10pct = 0.9973`; `0` closed live prospective settlements exist; external reviews remain pending.

# 14 Preliminary Survivors — Independent Validation Summary

**Generated UTC:** `2026-12-26T06:22:07.690882+00:00`  
**Recovery Commit Baseline:** `f2f91c7` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Overall Acceptance Status:** **`MANUAL_SIGNAL_NOT_READY`** (`NO_VALIDATED_CHAMPION` / `NO_VALIDATED_ECONOMIC_EDGE` / Live signal: **`WAIT`**)

All 84 tournament configurations remain frozen and preserved in `scratch/critical_recovery_results.json`. The 5 priority `D1 TREND_CONT_SHORT` leads were tested against unconditional SHORT and 7-day funding estimates (`+21.0 bps`) in `MULTI_REGIME_ECONOMIC_VALIDATION.md`.

- **Genuine alpha vs unconditional SHORT:** Only **`BTCUSDT` (`+53.99 bps`)** and **`ETHUSDT` (`+88.16 bps`)** beat unconditional SHORT on OOS.
- **Bearish beta only (underperformed unconditional SHORT):** `BNBUSDT` (`-27.02 bps`), `XRPUSDT` (`-39.35 bps`), `SOLUSDT` (`-109.88 bps`).
- **Cross-market independent cluster bound:** **`50` unique calendar weeks** across all 5 symbols.
- **Promotion status:** **None promoted** (requires multi-regime prospective SHADOW validation).

# Economic Accounting Reconciliation (`45.71%` vs `48.57%`)

**Generated UTC:** `2026-12-26T06:22:07.690882+00:00`  
**Recovery Commit Baseline:** `f2f91c7` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Overall Acceptance Status:** **`MANUAL_SIGNAL_NOT_READY`** (`NO_VALIDATED_CHAMPION` / `NO_VALIDATED_ECONOMIC_EDGE` / Live signal: **`WAIT`**)

**Root Cause Resolved (no historical data modified):**
- **`economic_outcome == 'WIN'`:** `32 / 70` = **`45.71%`** (`LOSS=35`, `WIN=32`, `BREAK_EVEN=3`)
- **Strict `net_r_1x > 0`:** `34 / 70` = **`48.57%`**

The 2-row difference comes from the `BREAK_EVEN` tolerance band containing 2 tiny-positive `net_r_1x` trades:

| Settlement ID | Instrument | Dir | Label | Gross R | Net R 1x | Net R 2x |
| --- | --- | --- | --- | ---: | ---: | ---: |
| `stl-bfa3754fa11fe4` | `DOODUSDT` | `LONG` | `BREAK_EVEN` | 0.0562 | -0.0468 | -0.1498 |
| `stl-41ffc513283811` | `KSMUSDT` | `LONG` | `BREAK_EVEN` | 0.1656 | 0.0048 | -0.156 |
| `stl-441dc98be1fd38` | `ANIMEUSDT` | `LONG` | `BREAK_EVEN` | 0.2151 | 0.0173 | -0.1805 |

# Final Manual Signal Economic Acceptance

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Overall Classification:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**
- **Safety Lock:** `shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false`.

## Strategy Acceptance Classifications

| Candidate | Classification | Reason |
|---|---|---|
| `BTCUSDT H4 SMA_TREND_LS` | `HISTORICALLY_PROMISING` | `+50.32%` @ `20 bps`, `PF 1.662`, `n=45` (DD `29.0%` > `10%`, needs prospective proof) |
| `XRPUSDT H1 TREND_SHORT_ONLY` | `HISTORICALLY_PROMISING` | `+38.15%` @ `20 bps`, `PF 1.570`, `n=71` (DD `21.71%` > `10%`, needs prospective proof) |
| `SOLUSDT H1 TREND_SHORT_ONLY` | `HISTORICALLY_PROMISING` | `+34.79%` @ `20 bps`, `PF 1.553`, `n=64` (DD `29.15%` > `10%`, needs prospective proof) |
| `ETHUSDT H1 DONCHIAN_BREAKOUT_20` | `RESEARCH_ONLY` | `+70.50%` @ `20 bps`, `PF 1.434 < 1.50`, MC `prob_dd_ge_10pct = 0.9973` |
| `C01`–`C06` live campaigns | `PROSPECTIVE_VALIDATION_PENDING` | `14` immutable predictions, `0` closed settlements |
| All strategies (manual real-account) | **`MANUAL_SIGNAL_NOT_READY` / `WAIT`** | No strategy yet satisfies calibration + `<=10%` DD + `>=30` independent prospective outcomes |

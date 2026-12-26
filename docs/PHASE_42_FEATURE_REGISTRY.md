# Phase 42 — Causal Feature Registry

**Generated (UTC):** `2026-12-26T03:50:55.420989+00:00`

- Evaluated 15 strictly causal features across groups `A`–`D`:
  - Price: `ret_1`, `ret_4`, `ret_12`, `ret_24`, `hl_range`, `body_ratio`.
  - Volume: `vol_chg_1`, `rel_vol_24`.
  - Structure: `ema_spread`, `rsi_14`, `atr_14_pct`, `vol_24`, `vol_ratio`.
  - Causal HTF: `h4_ret_1`, `h4_ema_spread` (shifted `+4h` so only closed H4 candles join!).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`

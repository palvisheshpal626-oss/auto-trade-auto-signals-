# Phase 42 — Data Leakage & Prefix-Invariance Audit

**Generated (UTC):** `2026-12-26T03:50:55.420989+00:00`

- **Prefix invariance check** on `BTCUSDT H1` (cutoff bar `2000`):
  - Columns checked: `ret_1, ret_24, ema_spread, rsi_14, atr_14_pct, rel_vol_24`
  - Max absolute diff: **`0.0`** -> **`passed = True`**
- **HTF H4 alignment:** shifted by `+4h` before `merge_asof(direction='backward')`.
- **Split isolation:** strict chronological `70/30` split with **`24h` embargo** (`cutoff=2026-06-20 01:00:00+00:00`).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`

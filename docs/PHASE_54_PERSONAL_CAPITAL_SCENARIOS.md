# Phase 54 — Personal Capital Scenarios

**Generated (UTC):** `2026-12-26T05:04:47.565797+00:00`

Live `BTCUSDT` ref price: **`49063.4`** (`1%` risk, `2%` stop distance, `0.001` BTC step, `100 USDT` min notional):

| Equity | Source | Risk Budget | Feasible | BTC Qty | Reason |
|---|---|---|---|---|---|
| `25 USDT` | `MANUAL_UNVERIFIED` | `0.25 USDT` | **`False`** | `0` | `QUANTITY_BELOW_STEP` |
| `50 USDT` | `MANUAL_UNVERIFIED` | `0.5 USDT` | **`False`** | `0` | `QUANTITY_BELOW_STEP` |
| `100 USDT` | `MANUAL_UNVERIFIED` | `1.0 USDT` | **`False`** | `0.001` | `BELOW_MIN_NOTIONAL` |
| `250 USDT` | `MANUAL_UNVERIFIED` | `2.5 USDT` | **`False`** | `0.002` | `BELOW_MIN_NOTIONAL` |
| `500 USDT` | `MANUAL_UNVERIFIED` | `5.0 USDT` | **`True`** | `0.005` | `OK` |
| `1000 USDT` | `MANUAL_UNVERIFIED` | `10.0 USDT` | **`True`** | `0.01` | `OK` |

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`

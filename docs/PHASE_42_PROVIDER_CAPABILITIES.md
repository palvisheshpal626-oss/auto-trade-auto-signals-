# Phase 42 — Provider Capabilities Registry

**Generated (UTC):** `2026-12-26T03:50:55.420989+00:00`

Registered in `PROVIDER_CAPABILITIES` (`phase42_data_platform.py`):
- `BINANCE_USDM_PUBLIC`, `BINANCE_COINM_PUBLIC`, `BINANCE_SPOT_PUBLIC`: official `data.binance.vision` archives + SHA256 checksums; **no** historical L2 depth archives (`supports_historical_l2_depth = False`).
- `BYBIT_DERIVATIVES`, `OKX_DERIVATIVES`: public OHLCV/trades/funding/OI; no checksummed L2 depth archive.
- `MT5_BROKER`: authenticated CFD history only (`public_api = False`).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`

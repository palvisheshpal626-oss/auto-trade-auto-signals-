# Phase 56 — Causal Factor Evaluation

**Generated UTC:** `2026-12-26T05:25:50.138475+00:00`  
**Acceptance ID:** `p56acc-2097c97ee60d`  
**Controller Checkpoint:** `p56-campaign-done`  
**SQLite `PRAGMA quick_check`:** `ok` (`p43_settlement_ledger=190`, `p35_immutable_predictions=5`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.8`, `execution_allowed=False`  
**Overall Verdict:** **`NO_APPROVED_CHAMPION`** | **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (`passed=23`, `failed=9`)

| Factor | Expression | Causal | Dev Rank IC | OOS Rank IC | Sign Stable |
| --- | --- | --- | ---: | ---: | --- |
| `zscore_72h` | `(c - c.rolling(72).mean()) / c.rolling(72).std()` | `True` | -0.0078 | -0.0926 | `True` |
| `ret_72h` | `c.pct_change(72)` | `True` | -0.0432 | -0.0692 | `True` |
| `range_pct` | `(h - l) / c` | `True` | -0.0309 | -0.0295 | `True` |
| `vol_24h` | `c.pct_change(1).rolling(24).std()` | `True` | -0.0277 | -0.0279 | `True` |
| `ret_24h` | `c.pct_change(24)` | `True` | 0.0067 | -0.022 | `False` |
| `vol_ratio_24h` | `v / v.rolling(24).mean()` | `True` | -0.0015 | -0.0191 | `True` |
| `zscore_24h` | `(c - c.rolling(24).mean()) / c.rolling(24).std()` | `True` | 0.0083 | -0.0082 | `False` |
| `vol_72h` | `c.pct_change(1).rolling(72).std()` | `True` | -0.0162 | -0.0059 | `True` |
| `ret_4h` | `c.pct_change(4)` | `True` | -0.0057 | -0.0035 | `True` |
| `ret_1h` | `c.pct_change(1)` | `True` | -0.0065 | -0.0005 | `True` |

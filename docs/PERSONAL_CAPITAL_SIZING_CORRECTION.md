# Exact Decimal Personal Capital Sizing Correction (Section 17)

**Generated UTC:** `2026-12-26T06:22:07.690882+00:00`  
**Recovery Commit Baseline:** `f2f91c7` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Overall Acceptance Status:** **`MANUAL_SIGNAL_NOT_READY`** (`NO_VALIDATED_CHAMPION` / `NO_VALIDATED_ECONOMIC_EDGE` / Live signal: **`WAIT`**)

Implemented in `backend/app/core/final_edge_validation.py` with regression test `backend/tests/test_final_edge_validation.py` verifying the exact BTC fixture (`price=48960.5`, `min_notional=50`, `step=0.001` → `min_qty=0.002`, `min_notional=97.921`, `min_cap_before_costs=195.842`, `100 USDT = WAIT`).

| Symbol | Price | Min Notional | Step | Min Valid Qty | Min Valid Notional | Min Cap (Before Cost) | Min Cap (After 10bps) | 25 | 50 | 100 | 250 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| `BTCUSDT` | 48960.5 | 50.0 | 0.001 | 0.002 | 97.921 | 195.842 | 205.6341 | `False` | `False` | `False` | `True` |
| `ETHUSDT` | 1559.15 | 20.0 | 0.001 | 0.013 | 20.26895 | 40.5379 | 42.564795 | `False` | `True` | `True` | `True` |
| `SOLUSDT` | 59.86 | 5.0 | 0.01 | 0.09 | 5.3874 | 10.7748 | 11.31354 | `True` | `True` | `True` | `True` |
| `BNBUSDT` | 462.15 | 5.0 | 0.01 | 0.02 | 9.243 | 18.486 | 19.4103 | `True` | `True` | `True` | `True` |
| `XRPUSDT` | 0.8034 | 5.0 | 0.1 | 6.3 | 5.06142 | 10.12284 | 10.628982 | `True` | `True` | `True` | `True` |
| `DOGEUSDT` | 0.04922 | 5.0 | 1.0 | 102.0 | 5.02044 | 10.04088 | 10.542924 | `True` | `True` | `True` | `True` |
| `ADAUSDT` | 0.1279 | 5.0 | 1.0 | 40.0 | 5.116 | 10.232 | 10.7436 | `True` | `True` | `True` | `True` |
| `XLMUSDT` | 0.1153 | 5.0 | 1.0 | 44.0 | 5.0732 | 10.1464 | 10.65372 | `True` | `True` | `True` | `True` |

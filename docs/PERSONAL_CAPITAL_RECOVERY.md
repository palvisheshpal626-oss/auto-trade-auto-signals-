# Live Binance USD-M Personal Capital Feasibility Recovery

**Generated UTC:** `2026-12-26T06:05:41.209479+00:00`  
**Baseline Commit:** `e09b79d` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (exploratory leads require prospective multi-regime validation before promotion)

**Critical Discovery:** Live Binance USD-M `exchangeInfo` shows lower actual `MIN_NOTIONAL` limits than earlier hardcoded `100 USDT` assumptions!

| Symbol | Live Price | Actual Min Notional (USDT) | Step Size | Min Capital (1% risk / 2% stop) | 25 USDT | 50 USDT | 100 USDT |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| `BTCUSDT` | 48960.5 | 50.0 | 0.001 | 100.0 | `False` | `False` | `True` |
| `ETHUSDT` | 1559.15 | 20.0 | 0.001 | 40.0 | `False` | `True` | `True` |
| `SOLUSDT` | 59.86 | 5.0 | 0.01 | 10.0 | `True` | `True` | `True` |
| `BNBUSDT` | 462.15 | 5.0 | 0.01 | 10.0 | `True` | `True` | `True` |
| `XRPUSDT` | 0.8034 | 5.0 | 0.1 | 10.0 | `True` | `True` | `True` |
| `DOGEUSDT` | 0.04922 | 5.0 | 1.0 | 10.0 | `True` | `True` | `True` |
| `ADAUSDT` | 0.1279 | 5.0 | 1.0 | 10.0 | `True` | `True` | `True` |
| `XLMUSDT` | 0.1153 | 5.0 | 1.0 | 10.0 | `True` | `True` | `True` |

- **`BTCUSDT` (`50 USDT` min notional):** feasible at **`100 USDT`** capital!
- **`ETHUSDT` (`20 USDT` min notional):** feasible at **`50 USDT`** capital!
- **`SOLUSDT`, `BNBUSDT`, `XRPUSDT`, `DOGEUSDT`, `ADAUSDT`, `XLMUSDT` (`5 USDT` min notional):** feasible even at **`10–25 USDT`** capital!

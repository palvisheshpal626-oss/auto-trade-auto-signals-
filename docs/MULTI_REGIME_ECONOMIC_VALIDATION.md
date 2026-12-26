# Multi-Regime Economic Validation (D1 TREND_CONT_SHORT vs Unconditional SHORT)

**Generated UTC:** `2026-12-26T06:22:07.690882+00:00`  
**Recovery Commit Baseline:** `f2f91c7` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Overall Acceptance Status:** **`MANUAL_SIGNAL_NOT_READY`** (`NO_VALIDATED_CHAMPION` / `NO_VALIDATED_ECONOMIC_EDGE` / Live signal: **`WAIT`**)

| Symbol | Uncond SHORT (10bps) | Strategy (10bps) | Strategy (31bps incl. 7d funding) | Alpha vs Uncond (bps) | Causal Bull (`prior50>0`) | Causal Bear (`prior50<0`) | Non-Overlap N |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `BTCUSDT` | 111.38 | 165.37 | 144.37 | 53.99 | 281.11 (`n=19`) | 177.29 (`n=211`) | 58 |
| `BNBUSDT` | 139.95 | 112.93 | 91.93 | -27.02 | 94.31 (`n=27`) | 135.35 (`n=226`) | 64 |
| `ETHUSDT` | 103.7 | 191.86 | 170.86 | 88.16 | 441.61 (`n=9`) | 168.86 (`n=244`) | 64 |
| `XRPUSDT` | 159.57 | 120.22 | 99.22 | -39.35 | 122.74 (`n=25`) | 106.91 (`n=293`) | 80 |
| `SOLUSDT` | 167.27 | 57.39 | 36.39 | -109.88 | -488.6 (`n=40`) | 156.87 (`n=241`) | 71 |

Unique calendar weeks across all 5 symbols: **`50`**.

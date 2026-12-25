# Multi-Market AI Analysis & Opportunity Ranking Report

**Date:** 2026-12-20  
**Engine:** `backend/app/data_intelligence/multi_market.py` (`analyze_ohlcv_bars`, `analyze_symbol_mtf`, `refresh_ranked_opportunities`)

---

## 1. Analysis Scope & Technical Stack

- **Timeframes:** `M15`, `H1`, `H4`, `D1` (via `analyze_symbol_mtf`; supports `M1`, `M5`, `M30`, `W1` where provider supports).
- **Indicators:** `EMA20/50/200`, `SMA20/50`, `RSI14`, `MACD(12,26,9)`, `ATR14`, `ADX14`, `Stochastic(14,3)`, `Bollinger Bands(20,2)` + bandwidth, **VWAP strictly on `EXCHANGE_*` volume only** (`None` on FX tick volume), `volume_spike_ratio` vs. 20-bar mean.
- **Structure & SMC:** Fractal pivot HH/HL/LH/LL, support/resistance, premium/discount zone, `BOS`/`CHoCH`, liquidity sweeps, equal highs/lows, active FVGs, opposing-candle Order Block candidate.
- **Confluence Rule:** Never triggers `BUY`/`SELL` from a single indicator — requires multi-timeframe agreement with zero opposing-direction timeframes.

---

## 2. Live Ranked Analytical Opportunities (`2026-12-20T10:14Z`)

All reference prices are tagged **`NON_EXECUTABLE_ANALYTICAL_REFERENCE`**, **`calibrated_probability: null`**, **`expected_net_value: null`**, **`execution_eligible: false`**.

| Symbol | Market | Decision | Rank Score | Regime | Cal. Prob | Executable |
|---|---|---|---:|---|---|---|
| `EURUSD` | `FOREX` | `SELL` *(weekend last-session)* | `82.96` | `BREAKOUT` | `UNAVAILABLE` | `False` |
| `GBPUSD` | `FOREX` | `SELL` *(weekend last-session)* | `72.73` | `RANGE` | `UNAVAILABLE` | `False` |
| `BTCUSDT` | `CRYPTO_SPOT` | `WAIT` | `39.31` | `TRANSITIONAL` | `UNAVAILABLE` | `False` |
| `SOLUSDT` | `CRYPTO_SPOT` | `WAIT` | `38.54` | `TRANSITIONAL` | `UNAVAILABLE` | `False` |
| `USDJPY` | `FOREX` | `WAIT` *(weekend last-session)* | `38.01` | `TRANSITIONAL` | `UNAVAILABLE` | `False` |

*(Total `8` opportunities persisted in `mm_opportunities` and `8` analysis snapshots in `mm_analysis_snapshots`.)*

---

## 3. Strategy & Safety Governance Preserved

- `VOL_EXPANSION_BREAKOUT` remains restricted strictly to `XAUUSD H1` frozen research scope.
- Suspended legacy strategies (`TF_01`, `BR_01`, `MR_01`, `SC_01`, `RV_01`) remain inactive.
- No analytical ranking can bypass M18 Independent Risk Firewall or submit orders.
- All M18/M19 regression tests (`test_m18_risk_engine.py`, `test_m19_execution.py`) passed without modification.

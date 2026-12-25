# PHASE 03 — SMC CAPABILITY REGISTRY

Unified engine: [smc_intelligence.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/smc_intelligence.py) (`cf-causal-smc-v3.0.0`)

- Market structure (`HH/HL/LH/LL/EQH/EQL/BOS/CHoCH/MSS`)
- Liquidity map (`BSL`/`SSL`, `EQH`/`EQL`, tagged `INFERRED_PRICE_ACTION_LIQUIDITY`)
- Liquidity sweep vs breakout (`CONFIRMED_SWEEP` / `LIQUIDITY_BREAKOUT`)
- Displacement (`NORMAL_MOVEMENT` / `MODERATE_DISPLACEMENT` / `STRONG_DISPLACEMENT` / `EXHAUSTION_CANDIDATE`)
- 3-candle causal FVGs (`OPEN` / `PARTIALLY_FILLED` / `MIDPOINT_REACHED` / `FULLY_FILLED`) + `BPR`
- Order block & breaker block candidates (`FRESH` / `PARTIALLY_MITIGATED` / `INVALIDATED` / `POTENTIAL_BREAKER`)
- Dealing range, equilibrium, premium/discount, and `OTE` (`0.62–0.79`)

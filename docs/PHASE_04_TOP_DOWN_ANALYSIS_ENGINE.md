# PHASE 04 — TOP DOWN ANALYSIS ENGINE

- Unified engine: [mtf_intelligence.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/mtf_intelligence.py) (`cf-causal-mtf-v4.0.0`).
- Synchronizes `D1`, `H4`, `H1`, and `M15` closed candles strictly as-of `decision_ts_ms`, producing standardized per-timeframe snapshots plus explainable `why_direction` and `why_not_opposite`.

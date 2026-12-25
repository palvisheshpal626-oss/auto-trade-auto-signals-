# PHASE 03 — OPEN SOURCE EVALUATION

- Reused internal verified NumPy/TA-Lib causal implementations (`cf-causal-smc-v3.0.0`) rather than copying third-party SMC repos that frequently backdate swing/mitigation indices.
- Preserved production Python `3.13.17` and isolated Python `3.11.17` (`Py311QuantBridge` v`1.0.0`: `PyPortfolioOpt 1.6.0`, `ruptures v1.1.10`, `CatBoost 1.2.10`).

# PHASE 02 — OPEN SOURCE EVALUATION

| Library | Version | Runtime | Status | Notes |
|---|---|---|---|---|
| `TA-Lib` | `0.8.4` | Py `3.13.17` | **INTEGRATED** | `61` `CDL*` detectors wrapped in `causal_pattern_engine.py`. |
| `NumPy` / `SciPy` | `2.5.5` / `1.18.1` | Py `3.13.17` | **INTEGRATED** | ATR, geometry, swings, zones, trendlines. |
| `scikit-learn` | `1.10.0` | Py `3.13.17` | **RETAINED** | Research & calibration models. |
| `ruptures` / `PyPortfolioOpt` / `CatBoost` | `1.1.10` / `1.6.0` / `1.2.10` | Py `3.11.17` bridge | **INTEGRATED** | Via `Py311QuantBridge` v`1.0.0`. |
| `cv2` / `tslearn` / `pandas_ta` | Missing | — | **NOT INSTALLED** | Not required for structured OHLCV causal pattern engine. |

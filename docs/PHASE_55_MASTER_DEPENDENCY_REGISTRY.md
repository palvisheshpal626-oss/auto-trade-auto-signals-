# Phase 55 — Master Dependency Registry

**Generated (UTC):** `2026-12-26T05:12:24.676035+00:00`  
**Python Version:** `3.13.17` (preserved, never downgraded)  
**Total Unique Dependencies:** `55` | **Unclassified:** **`0`**  
**Status Summary:** `{"BLOCKED_COMPATIBILITY": 10, "BLOCKED_EXTERNAL_SERVICE": 1, "BLOCKED_LICENSE": 1, "BLOCKED_RESOURCE_LIMIT": 4, "IMPORT_VERIFIED": 38, "INSTALLED": 1}`

| ID | Name | Version | Status | Blocker / Notes |
|---|---|---|---|---|
| `dep-numpy` | NumPy | `2.5.5` | `IMPORT_VERIFIED` | - |
| `dep-pandas` | Pandas | `3.1.2` | `IMPORT_VERIFIED` | - |
| `dep-scipy` | SciPy | `1.18.1` | `IMPORT_VERIFIED` | - |
| `dep-sklearn` | Scikit-learn | `1.10.0` | `IMPORT_VERIFIED` | - |
| `dep-lightgbm` | LightGBM | `4.7.0` | `IMPORT_VERIFIED` | - |
| `dep-xgboost` | XGBoost | `3.4.1` | `IMPORT_VERIFIED` | - |
| `dep-torch` | PyTorch | `2.15.0+cpu` | `IMPORT_VERIFIED` | - |
| `dep-river` | River | `0.27.0` | `IMPORT_VERIFIED` | - |
| `dep-optuna` | Optuna | `5.1.0` | `IMPORT_VERIFIED` | - |
| `dep-mlflow` | MLflow | `3.18.1` | `IMPORT_VERIFIED` | - |
| `dep-shap` | SHAP | `0.54.1` | `IMPORT_VERIFIED` | - |
| `dep-statsmodels` | Statsmodels | `0.15.0` | `IMPORT_VERIFIED` | - |
| `dep-duckdb` | DuckDB | `2.0.1` | `IMPORT_VERIFIED` | - |
| `dep-pyarrow` | PyArrow | `26.0.1` | `IMPORT_VERIFIED` | - |
| `dep-polars` | Polars | `2.2.0` | `IMPORT_VERIFIED` | - |
| `dep-httpx` | HTTPX | `0.28.1` | `IMPORT_VERIFIED` | - |
| `dep-websockets` | websockets | `15.0.1` | `IMPORT_VERIFIED` | - |
| `dep-psutil` | psutil | `7.2.2` | `IMPORT_VERIFIED` | - |
| `dep-tenacity` | Tenacity | `9.2.1` | `IMPORT_VERIFIED` | - |
| `dep-structlog` | Structlog | `26.1.0` | `IMPORT_VERIFIED` | - |
| `dep-apscheduler` | APScheduler | `3.11.3` | `IMPORT_VERIFIED` | - |
| `dep-faster-whisper` | faster-whisper | `1.2.1` | `IMPORT_VERIFIED` | - |
| `dep-openwakeword` | openWakeWord | `0.6.0` | `IMPORT_VERIFIED` | - |
| `dep-piper` | piper-tts | `1.9.2` | `IMPORT_VERIFIED` | - |
| `dep-sounddevice` | sounddevice | `0.5.6` | `IMPORT_VERIFIED` | - |
| `dep-sentence-transformers` | sentence-transformers | `6.3.0` | `IMPORT_VERIFIED` | - |
| `dep-langgraph` | LangGraph | `1.3.3` | `IMPORT_VERIFIED` | - |
| `dep-pydantic` | Pydantic | `2.14.4` | `IMPORT_VERIFIED` | - |
| `dep-fastapi` | FastAPI | `0.168.1` | `IMPORT_VERIFIED` | - |
| `dep-onnxruntime` | ONNX Runtime | `1.32.0` | `IMPORT_VERIFIED` | - |
| `dep-hmmlearn` | hmmlearn | `0.3.3` | `IMPORT_VERIFIED` | - |
| `dep-ruptures` | Ruptures | `1.1.10` | `IMPORT_VERIFIED` | - |
| `dep-arch` | ARCH | `9.0.0` | `IMPORT_VERIFIED` | - |
| `dep-ta` | ta | `0.11.0` | `IMPORT_VERIFIED` | - |
| `dep-ccxt` | CCXT | `-` | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-prometheus` | prometheus-client | `0.27.0` | `IMPORT_VERIFIED` | - |
| `dep-catboost` | CatBoost | `-` | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-evidently` | Evidently | `0.7.23` | `INSTALLED` | cannot import name 'infer_dtype_from_object' from 'pandas.core.dtypes.common' (E:\AI tool for tr\backend\.venv\Lib\site- |
| `dep-mapie` | MAPIE | `-` | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-lifelines` | lifelines | `-` | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-quantstats` | QuantStats | `0.0.86` | `IMPORT_VERIFIED` | - |
| `dep-vectorbt` | VectorBT | `1.2.2` | `IMPORT_VERIFIED` | - |
| `dep-backtesting` | Backtesting.py | `0.6.6` | `IMPORT_VERIFIED` | - |
| `dep-pyportfolioopt` | PyPortfolioOpt | `-` | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-riskfolio` | Riskfolio-Lib | `-` | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-qlib` | Microsoft Qlib | `-` | `BLOCKED_COMPATIBILITY` | Requires isolated Python <=3.11 research env; production stays Python 3.13. |
| `dep-rdagent` | Microsoft RD-Agent | `-` | `BLOCKED_EXTERNAL_SERVICE` | Requires external LLM API credentials and isolated research runtime. |
| `dep-fincept` | Fincept Terminal | `-` | `BLOCKED_LICENSE` | Standalone terminal repository with license review required; do not overwrite existing app. |
| `dep-nautilus` | NautilusTrader | `-` | `BLOCKED_COMPATIBILITY` | Compiled Rust/Cython wheels; requires isolated compatible Python env. |
| `dep-hftbacktest` | HftBacktest | `-` | `BLOCKED_RESOURCE_LIMIT` | Historical L2 order-book archives unavailable (HISTORICAL_DEPTH_UNAVAILABLE). |
| `dep-tsfresh` | tsfresh | `-` | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-deap` | DEAP | `-` | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-pysr` | PySR | `-` | `BLOCKED_RESOURCE_LIMIT` | Requires Julia runtime installation; skipped to preserve disk & stability. |
| `dep-chronos` | Chronos | `-` | `BLOCKED_RESOURCE_LIMIT` | CPU-only host (cuda_available=False); large pretrained weights deferred. |
| `dep-timesfm` | TimesFM | `-` | `BLOCKED_RESOURCE_LIMIT` | CPU-only host (cuda_available=False); large pretrained weights deferred. |

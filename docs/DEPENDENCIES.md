# Dependency Inventory — Master Blueprint Reference

Per Phase 1 rules, only the dependencies required for the foundation are installed now. Future-phase libraries from Section 6 of the Master Blueprint (`AI Autonomous Trading System — Complete Tool Development Blueprint.pdf`) are tracked here for Phases 2–8.

## Phase 1 Installed Dependencies (Backend)

- **Web & Validation**: `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `httpx`
- **Trading Bridge**: `MetaTrader5`
- **Local Storage**: `redis`, `duckdb`, `sqlite3` (Python stdlib), `alembic`
- **Data Processing**: `numpy`, `pandas`, `polars`
- **Cloud Persistence**: `supabase`
- **Logging**: `loguru`, `structlog`
- **Testing & Lint**: `pytest`, `pytest-asyncio`, `hypothesis`, `ruff`

## Phase 1 Installed Dependencies (Frontend)

- `next`, `react`, `react-dom`, `typescript`, `tailwindcss`, `@tailwindcss/postcss`, `lucide-react`

## Future Phase Dependencies (Not Installed in Phase 1)

| Phase | Category | Planned Libraries (Master Blueprint Sec. 6) |
|---|---|---|
| Phase 2 | Scheduling & Core Data | `APScheduler`, `psycopg` / `asyncpg`, `scipy` |
| Phase 3 | Technical Analysis & SMC | `TA-Lib`, `pandas-ta`, `numba`, `plotly`, `mplfinance` |
| Phase 3 | News & Financial NLP | `finnhub-python`, `feedparser`, `aiohttp`, `trafilatura`, `beautifulsoup4`, `spacy`, `transformers`, `rapidfuzz`, `dateparser` |
| Phase 4 | Backtesting & Optimization | `vectorbt`, `optuna`, `quantstats`, `statsmodels`, `empyrical` |
| Phase 4 | ML, Deep Learning & AI Agents | `scikit-learn`, `xgboost`, `lightgbm`, `catboost`, `torch`, `shap`, `mlflow`, `langgraph`, `pydantic-ai`, `instructor`, `litellm`, `chromadb` / `faiss-cpu` |
| Phase 6 | Frontend Charts & Grids | `lightweight-charts`, `echarts`, `plotly.js`, `ag-grid-react`, `zustand`, `@tanstack/react-query` |

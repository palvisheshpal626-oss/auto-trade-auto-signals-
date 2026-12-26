# Research Integration Final Report

- **`FUNCTIONALLY_INTEGRATED`:** Isolated `research_envs/fincept` (`Python 3.11.17`, `numpy 2.4.6`, `pandas 3.1.2`, `catboost 1.2.10`, `pypfopt 1.6.0`, `ruptures v1.1.10`) verified on real DuckDB H1 data (`portfolio_hrp`, `ruptures_changepoint`, `RC=0`).
- **`PARTIALLY_INTEGRATED`:** `backend/.venv` (`vectorbt`, `nautilus_trader`, `hftbacktest`, `cryptofeed`, `ccxt`, `trafilatura`, `htmldate`; known `pip check` pins preserved).
- **`BLOCKED_EXTERNAL_DEPENDENCY`:** `qlib`, `rdagent`, `pysr` + Julia (pending Windows pagefile enablement + RD-Agent LLM config).

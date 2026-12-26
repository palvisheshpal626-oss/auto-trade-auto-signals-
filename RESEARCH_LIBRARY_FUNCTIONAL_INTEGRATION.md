# Research Library Functional Integration

| Environment / Library | Status | Verified Evidence |
|---|---|---|
| `research_envs/fincept` (`Python 3.11.17`, `numpy 2.4.6`, `pandas 3.1.2`, `catboost 1.2.10`, `pypfopt 1.6.0`, `ruptures v1.1.10`) | `FUNCTIONALLY_INTEGRATED` | Executed `quant_worker.py` `health`, `portfolio_hrp`, and `ruptures_changepoint` on real DuckDB H1 data (`RC=0`) |
| `backend/.venv` (`vectorbt`, `nautilus_trader`, `hftbacktest`, `cryptofeed`, `ccxt`, `trafilatura`, `htmldate`) | `PARTIALLY_INTEGRATED` | Installed; `pip check` preserves `numpy 2.2.6` and `charset_normalizer 3.4.7` pins |
| `qlib`, `rdagent`, `pysr` + Julia | `BLOCKED_EXTERNAL_DEPENDENCY` | Deferred pending Windows pagefile enablement (`0 MB` pagefile, `2.24 GB` free commit) + RD-Agent LLM config |

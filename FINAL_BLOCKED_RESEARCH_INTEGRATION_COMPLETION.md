# Final Blocked Quantitative Research Integration Completion

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance`
**Baseline Commit:** `588a939`
**Report Date:** `2026-12-26` (UTC)
**Readiness Status:** `LEVEL 2 — SHADOW_RESEARCH_SIGNALS` | `NO_VALIDATED_ECONOMIC_EDGE` | `CALIBRATED_PROBABILITY_UNAVAILABLE` | `MANUAL_SIGNAL_NOT_READY` | Live Manual Signal: **`WAIT`**
**Phase 61:** NOT CREATED (per operator lock)

---

## 1. Windows Resource Recovery Verification

| Metric | Before Research Session (Initial Turn) | After All Installations & Workloads |
| :--- | :--- | :--- |
| `AutomaticManagedPagefile` | `True` | `True` |
| Active Pagefile | `C:\pagefile.sys` (`15,872 MB` allocated; `19 MB` current; `22 MB` peak) | `C:\pagefile.sys` (`15,872 MB` allocated; `42 MB` current; `57 MB` peak) |
| Physical RAM (`Free / Total`) | `4,650.8 / 15,599.4 MB` | `4,887.8 / 15,599.4 MB` |
| Virtual Commit (`Free / Total`) | `18,363.3 / 31,471.4 MB` | `16,642.7 / 31,471.4 MB` |
| `C:` Free Space | `90.34 GB` | `89.20 GB` |
| `E:` Free Space | `36.20 GB` | `33.84 GB` |

*Note:* The earlier `2,845 MB` pagefile reported by Windows expanded automatically to `15,872 MB` under `AutomaticManagedPagefile=True`, eliminating the commit-limit bottleneck.

---

## 2. Isolated Python Environment & Dependency Matrix

All new research stacks were installed sequentially (`UV_CONCURRENT_DOWNLOADS=2`, `UV_HTTP_TIMEOUT=120`) into isolated **CPython 3.11.17** virtual environments under `E:\AI tool for tr\research_envs\` so the production Python `3.13.17` backend (`backend\.venv`) remained untouched and stable.

| Environment | Python | Packages Checked (`uv pip check`) | Result | Key Installed Versions |
| :--- | :--- | :--- | :--- | :--- |
| `research_envs\py311_quant` | `3.11.17` | `82` packages (`81 ms`) | **`PASS` (`RC=0`)** | `vectorbt==1.2.3`, `pysr==2.7.3`, `juliacall==0.9.36`, `juliapkg==0.1.28`, `duckdb==2.0.1`, `numpy==2.4.6`, `pandas==3.1.2`, `trafilatura==2.4.0`, `htmldate==1.11.0`, `charset-normalizer==3.5.3` + Julia **`1.13.5`** (`SymbolicRegression v2.7.2`, `PythonCall v0.9.36`) |
| `research_envs\py311_qlib` | `3.11.17` | `191` packages (`10 ms`) | **`PASS` (`RC=0`)** | `pyqlib==0.9.7`, `lightgbm==4.7.0`, `mlflow==3.19.0`, `cvxpy==1.10.0`, `duckdb==2.0.1`, `numpy==2.4.6`, `pandas==3.1.2`, `scikit-learn==1.9.1` |
| `research_envs\py311_exec` | `3.11.17` | `15` packages (`1 ms`) | **`PASS` (`RC=0`)** | `nautilus-trader==1.221.0`, `duckdb==2.0.1`, `numpy==2.4.6`, `pandas==2.3.3`, `pyarrow==27.0.0` |
| `research_envs\fincept` | `3.11.17` | `37` packages (`42 ms`) | **`PASS` (`RC=0`)** | `catboost==1.2.10`, `pypfopt==1.6.0`, `ruptures==1.1.10`, `numpy==2.4.6` (verified prior commit `76ac282`) |
| `backend\.venv` (production) | `3.13.17` | `327` packages (`453 ms`) | `RC=1` (unchanged) | 3 known upstream pins untouched: `trafilatura` (`charset-normalizer>=3.5.3` vs `3.4.7`), `htmldate` (`>=3.5.2` vs `3.4.7`), `vectorbt` (`numpy>=2.4.6` vs `2.2.6`). **All 3 conflicts are fully resolved in `research_envs\py311_quant`.** |

---

## 3. Functional Integration Classification & Real Market-Data Results

| Library / Stack | Environment | Classification | Real Workload & Verified Output |
| :--- | :--- | :--- | :--- |
| **VectorBT `1.2.3`** | `research_envs\py311_quant` | **`FUNCTIONALLY_INTEGRATED`** | Executed DuckDB H4 `SMA(20)/SMA(50)` crossover backtests (`fees=0.001`, `slippage=0.0005`, `init_cash=1000`): see §4.1 (`TEST_RC=0`). |
| **Julia `1.13.5` + PySR `2.7.3`** | `research_envs\py311_quant` | **`FUNCTIONALLY_INTEGRATED`** | Installed official Julia `1.13.5` (`julia_env\pyjuliapkg\install\bin\julia.exe`), precompiled `102` Julia packages (`SymbolicRegression v2.7.2`, `PythonCall v0.9.36`), and executed causal purged symbolic regression on DuckDB `ETHUSDT` H1 (`5.69 s`, `PYSR_RC=0`): see §4.2. |
| **Trafilatura `2.4.0` + Htmldate `1.11.0`** | `research_envs\py311_quant` | **`FUNCTIONALLY_INTEGRATED`** | Extracted `138` chars and date `2026-12-26` cleanly alongside `numpy==2.4.6` & `charset-normalizer==3.5.3` (`TEST_RC=0`). |
| **Qlib `0.9.7` + LightGBM `4.7.0` + MLflow `3.19.0`** | `research_envs\py311_qlib` | **`FUNCTIONALLY_INTEGRATED`** | Executed multi-asset D1 Alpha158-style factor & LightGBM ranking backtest across `BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT` (`7,399` rows, `0.72 s`, `QLIB_TEST_RC=0`): see §4.3. |
| **NautilusTrader `1.221.0`** | `research_envs\py311_exec` | **`FUNCTIONALLY_INTEGRATED`** | Executed event-driven `BacktestEngine` replay on last `1,000` DuckDB `BTCUSDT` H4 bars (`0.44 s`, `23/23` orders **`FILLED`**, `12` positions, `net_pnl_usdt=-4.2071`, `RC=0`): see §4.4. |
| **Fincept-compatible Analytics** (`PyPortfolioOpt 1.6.0`, `Ruptures 1.1.10`, `CatBoost 1.2.10`) | `research_envs\fincept` | **`FUNCTIONALLY_INTEGRATED`** | Verified `uv pip check` (`37` pkgs, `RC=0`) and real DuckDB H1 `portfolio_hrp` / `ruptures_changepoint` execution (commit `76ac282`). |
| **RD-Agent** | — | **`BLOCKED_EXTERNAL_DEPENDENCY`** | Requires an authorized LLM API key or local Ollama endpoint. Verified `OPENAI_API_KEY_SET=False`, `ANTHROPIC_API_KEY_SET=False`, `GEMINI_API_KEY_SET=False`, `DEEPSEEK_API_KEY_SET=False`, `OLLAMA_CMD=False`. No external service purchased and no LLM calls fabricated. |
| **Cryptofeed `2.4.1`** | — | **`BLOCKED_EXTERNAL_DEPENDENCY`** | Failed compiling `order-book==0.6.1` C extension on Windows (`error: Microsoft Visual C++ 14.0 or greater is required`). Production Binance USD-M WebSocket feed remains natively operational in `scripts/shadow_ws_monitor.py`. |
| **HftBacktest `2.4.4`** | — | **`BLOCKED_EXTERNAL_DEPENDENCY`** | Dependency `bokeh==3.9.2` failed DNS resolution (`os error 11001`) during install (pulls `holoviews`/`panel`/`bokeh` visualization stack). Also, historical L2 order-book archives are not yet collected (current archive has H1/H4/D1 candles + live `@bookTicker`/`@trade` snapshots). |

---

## 4. Detailed Functional Workload Evidence

### 4.1 VectorBT `1.2.3` — DuckDB H4 `SMA(20)/SMA(50)` (`fees=0.001`, `slippage=0.0005`)

| Symbol | TF | Bars | Total Return | Sharpe Ratio | Max Drawdown | Trades | Win Rate |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `BTCUSDT` | H4 | `5,216` | `+3.57%` | `0.195` | `-36.04%` | `61` | `40.98%` |
| `ETHUSDT` | H4 | `5,216` | `-30.65%` | `-0.166` | `-51.33%` | `61` | `37.70%` |
| `SOLUSDT` | H4 | `5,204` | `-3.35%` | `0.200` | `-40.66%` | `56` | `41.07%` |

*Honest note:* Unfiltered `SMA(20)/SMA(50)` long-only H4 crossover does **not** meet acceptance criteria (high drawdowns, ~38–41% WR).

### 4.2 PySR `2.7.3` + Julia `1.13.5` — Causal `ETHUSDT` H1 Symbolic Regression

- **Target:** Forward 24h net return at `20 bps` round-trip cost (label only; strictly causal features `ret_1`, `ret_6`, `ret_24`, `vol_24`, `sma_ratio`, `rvol_24`).
- **Split:** Chronological `876` train bars / `24`-bar purge+embargo / `600` test bars (`parallelism="serial"`, `maxsize=12`, `parsimony=0.005`, `elapsed=5.69 s`).
- **Discovered Equation (complexity `10`):** `-0.013194601 + (abs(ret_24) * ((-0.013194601 - ret_24) - ret_24))`
- **Metrics:** `train_corr=0.28262`, `test_corr=0.16414`, `test_rmse=0.046534` vs `baseline_zero_rmse=0.046145`.
- **Exploratory LONG Signal Slice (`pred > 0`):** `28` overlapping 24h bars (not independent trades), mean net return `+3.0145%`, win rate `60.71%`.
- **Decision:** **`RESEARCH_CANDIDATE_NOT_PROMOTED`** — `test_rmse` is worse than predicting zero, and `28` overlapping 24h bars are insufficient independent evidence.

### 4.3 Qlib `0.9.7` + LightGBM `4.7.0` — 5-Asset Crypto D1 Factor Ranking

- **Universe:** `BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT` (`7,399` D1 rows; `4,430` train / `2`-day embargo / `2,959` test across `591` days; `elapsed=0.72 s`).
- **Causal Features:** `KMID`, `KLEN`, `ROC5`, `ROC10`, `MA5`, `MA20`, `STD20`, `VMA5`.
- **Metrics:** `mean_ic=+0.00919`, `mean_rank_ic=+0.01058`, `gross_cum_return_pct=-18.46%`, `net_20bps_cum_return_pct=-75.03%`.
- **Qlib `risk_analysis` (net `20 bps`):** `mean=-0.00228`, `std=0.01119`, `annualized_return=-0.54318`, `information_ratio=-3.14509`, `max_drawdown=-1.35653`.
- **Decision:** **`RESEARCH_CANDIDATE_NOT_PROMOTED`** — daily top-1/bottom-1 turnover fails severely after `20 bps` costs.

### 4.4 NautilusTrader `1.221.0` — Event-Driven `BTCUSDT-PERP.BINANCE` H4 Replay

- **Config:** `OmsType.NETTING`, `AccountType.MARGIN`, `starting_balances=[Money(10_000, USDT)]`, `size_precision=3`, `qty="0.010"`, last `1,000` DuckDB H4 bars (`elapsed=0.44 s`).
- **Execution:** `23` orders submitted → **`23 FILLED`**, `12` positions.
- **Equity:** `10,000.0000` → **`9,995.7929 USDT`** (`net_pnl_usdt=-4.2071`, `net_return_pct=-0.0421%`).
- **Data Limitation:** OHLCV H4 bar replay only (no historical L2 order-book depth).
- **Decision:** **`RESEARCH_CANDIDATE_NOT_PROMOTED`**.

---

## 5. Runtime State & Production Preservation

- **Production backend (`backend/.venv`):** Zero code or package modifications; `git status` clean prior to writing this report.
- **Scheduled task `AITradingTerminal_ShadowSupervisor`:** Registered, state observed as **`Ready`** (not actively executing a worker process at the time of inspection after host restart; not modified, unregistered, or duplicated).
- **Historical records, frozen C01–C06 campaigns, SQLite/DuckDB databases, M01–M24 modules, Electron app, MOTI:** Completely preserved.

---

## 6. Immutable Safety Locks

- `shadow_mode=true`
- `live_trading_enabled=false`
- `real_trading_authorized=false`
- `auto_promotion_applied=false`
- `adapter_capability=DATA_ONLY`
- `min_reward_risk=1.80`
- `execution_allowed=false`
- **Public GitHub remote (`https://github.com/palvisheshpal626-oss/auto-trade-auto-signals-`):** **NOT pushed** (local commit only).
- **No Phase 61 created.**
- **Final Signal Gate:** **`MANUAL_SIGNAL_NOT_READY`** | Live Manual Signal: **`WAIT`**.

# Phase 10 Progress Report — M15 Advanced Quantitative Backtesting & Strategy Validation Lab

## Scope Implemented (M15 Only)
- **Historical Market Data Manager (`backend/app/research/data_manager.py`):**
  - Integrates with M01 (`MarketDataEngine.ohlc.get_candles_by_count` and `symbols.get_symbol`), DuckDB, and Parquet (`data/parquet/historical/`).
  - Performs strict integrity checks: duplicate timestamps, invalid OHLC relationships, zero/negative prices, negative spreads, intraday time gaps, and insufficient history (`bar_count < 50` marks run `INCOMPLETE` without fabricating bars).
- **Realistic Transaction Cost Engine (`backend/app/research/cost_engine.py`):**
  - Models Bid/Ask spread, commission per lot, slippage scenarios (`NORMAL`, `ELEVATED`, `SEVERE`), overnight swap, contract size, pip/point size, and quote-to-account conversion.
  - Enforces conservative intrabar SL/TP fill rule (if both SL and TP are hit on the same bar, SL wins and `conservative_intrabar_flag=True`).
  - Explicitly labels `BROKER_SPEC` vs `ESTIMATED` cost provenance.
- **Vectorized Backtest Runner & 14+ Metrics (`backend/app/research/backtester.py`):**
  - Reuses exact M12 `BaseStrategy.generate_signal(ctx)` instances causally on closed bars (zero lookahead, no rewritten strategy logic).
  - Cross-checks with `vectorbt.Portfolio.from_signals` (`vectorbt_stats`) and simulates SL, TP, trailing stop, break-even, max concurrent positions, equity curve, and monthly returns.
  - Computes 24 performance metrics via `quantstats`, `empyrical-reloaded`, and `numpy`.
- **Walk-Forward, Monte Carlo, MT5 Tester Bridge & Validation (`backend/app/research/validation.py`):**
  - Chronological rolling/anchored Walk-Forward validation (`train_end_utc <= test_start_utc`), OOS score, consistency, and overfitting detection.
  - Deterministic seeded Monte Carlo resampling + `+50%` transaction cost stress test + equity percentile bands (`p5`, `p25`, `p50`, `p75`, `p95`).
  - Honest MT5 Strategy Tester Bridge (`automated_execution_supported=False`, `.ini` config preview, manual terminal steps).
  - `StrategyValidationManager` updates M12 `StrategyRegistry` validation status and metrics without auto-promoting `live_eligible` to `True`.
- **Coordinator, Persistence & API (`backend/app/research/engine.py`, `backend/app/api/backtesting_routes.py`, `backend/app/persistence/sqlite_store.py`):**
  - 17 REST endpoints under `/api/v1/backtesting/*` including async/sync runs, multi-strategy/multi-symbol/multi-timeframe batch runs, comparison, validation leaderboard, dataset sync, MT5 tester status, and JSON/CSV exports.
  - SQLite migration `0005_m15_backtest_lab` (`m15_backtest_runs`, `m15_strategy_validation`) + optional Supabase `backtest_runs` sync.
- **Frontend Workspace (`frontend/src/app/backtesting/page.tsx`, `frontend/src/components/TerminalShell.tsx`):**
  - Dedicated `/backtesting` workspace with configuration form, recent runs sidebar, 14+ metrics grid, SVG equity curve, cost breakdown, Walk-Forward folds table, Monte Carlo panel, trade ledger, validation leaderboard, DuckDB/Parquet dataset inspector, and MT5 Strategy Tester bridge view.

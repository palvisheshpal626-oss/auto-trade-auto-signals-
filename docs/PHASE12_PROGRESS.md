# Phase 12 Progress Report — M17 Advanced Paper Trading Engine & Virtual Broker

## Scope Implemented (M17 Only)
- **Virtual Paper Broker (`backend/app/paper_trading/broker.py`):**
  - Strictly isolated from MT5 `order_send()` — never sends real broker orders or modifies real balances.
  - Supports Market Buy/Sell, Buy/Sell Limit, and Buy/Sell Stop orders with idempotency deduplication, Bid/Ask-side fills, configurable slippage models (`FIXED`, `SPREAD_SENSITIVE`, `VOLATILITY_SENSITIVE`), commission, overnight swap, margin/exposure checks, stale/missing quote rejection, and gap-aware SL/TP/Trailing Stop/Break-Even/Partial Close monitoring.
- **Paper Trading Coordinator & Analytics (`backend/app/paper_trading/engine.py`):**
  - Supports `MANUAL`, `AUTOMATED`, `STRATEGY_SPECIFIC`, `MULTI_STRATEGY`, `MULTI_SYMBOL`, and `HISTORICAL_REPLAY` modes.
  - Consumes M14 `TradeIntent` contracts, exposes M12–M16 strategy enable/disable & version selection, computes 14-metric `StrategyLeaderboard` (`COMBINED`, `PAPER`, `OOS`, `BACKTEST`) and `PaperAnalytics`.
  - Full SQLite persistence & restart recovery (`0007_m17_paper_trading`: `m17_account`, `m17_orders`, `m17_positions`, `m17_trades`, `m17_logs`), plus Redis state caching.
- **FastAPI & Next.js UI (`backend/app/api/paper_routes.py`, `frontend/src/app/paper/page.tsx`):**
  - 28 REST endpoints under `/api/v1/paper/*`.
  - `/paper` workspace with Virtual Account KPIs, Control Center (`Start`, `Pause`, `Resume`, `Stop`, confirmed `Reset`), Manual Virtual Order ticket, Open Positions (Partial/Full Close), Orders, Trades, 14-Metric Strategy Leaderboard, Equity Curve, Settings, and Logs.

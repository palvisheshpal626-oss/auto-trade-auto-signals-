# Architecture & Setup Reference

## 1. Master Blueprint Reference
- **File:** `E:\AI tool for tr\AI Autonomous Trading System — Complete Tool Development Blueprint.pdf`
- **Scope:** 24 cohesive modules (`M01`–`M24`), 4-tier hybrid storage, 25 dashboard screens (4 foundation screens in Phase 1).

## 2. Four-Tier Hybrid Storage Architecture (Phase 1 Foundation)
1. **Tier 1 — Redis (`127.0.0.1:6379`)**: In-memory hot cache & locks. Optional in Phase 1; degrades gracefully to `unavailable` if Redis/Docker is not running.
2. **Tier 2 — DuckDB + Parquet (`./data/duckdb/research.duckdb`, `./data/parquet/`)**: Analytical research store, strictly separated from transactional SQLite.
3. **Tier 3 — SQLite WAL (`./data/sqlite/trading_system.db`)**: Local transactional & outbox store configured with `PRAGMA journal_mode=WAL;`, `synchronous=NORMAL`, `foreign_keys=ON`, `busy_timeout=5000`, and `PRAGMA quick_check` health verification.
4. **Tier 4 — Supabase PostgreSQL & Storage**: Backend-only cloud persistence via `supabase-py` using `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`. Never exposed to the frontend. Supabase Auth is not used.

## 3. MetaTrader 5 Integration (Phase 1 Read-Only Bridge)
- **Executable Path:** `C:\Program Files\MetaTrader 5\terminal64.exe`
- **Architecture:** 64-bit Python 3.13 + 64-bit `MetaTrader5` package matching Win64 MT5 terminal.
- **Safety:** Phase 1 `MT5Service` only performs `initialize()`, `shutdown()`, `terminal_info()`, and `account_info()`. Order placement (`order_send`) is not implemented in Phase 1.

## 4. Environment Variables (`.env`)
| Variable | Purpose | Required in Phase 1 |
|---|---|---|
| `BACKEND_HOST` / `BACKEND_PORT` | Loopback binding (`127.0.0.1:8000`) | Yes (defaults set) |
| `MT5_TERMINAL_PATH` | Path to `terminal64.exe` | Yes |
| `MT5_LOGIN` / `MT5_PASSWORD` / `MT5_SERVER` | Optional explicit MT5 login | Optional (attaches to active terminal if blank) |
| `REDIS_URL` / `REDIS_ENABLED` | Local Redis connection | Optional |
| `SQLITE_PATH` / `DUCKDB_PATH` / `PARQUET_DIR` | Local storage paths | Yes (defaults set) |
| `SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` | Backend-only Supabase credentials | Optional in Phase 1 (documented if pending) |

## 5. Next Development Phase
**Phase 2: Core Data & Scanner** (PDF Sec. 10):
- Build `M01` symbol discovery (`mt5.symbols_get()`), tick/OHLCV collector, DuckDB/Parquet writer.
- Build `M02` 100–200+ symbol concurrent scanner.
- Implement Alembic migrations & Supabase 11-table schema sync.

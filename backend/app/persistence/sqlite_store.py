"""Tier 3 Local Storage: SQLite WAL connection, M01 buffer, checkpoints & outbox."""

import json
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loguru import logger


class SQLiteStore:
    """Manages the local SQLite database in Write-Ahead Logging (WAL) mode."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._initialized = False

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=10.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Connection]:
        """Provide an atomic SQLite transaction with automatic commit/rollback."""
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            yield conn
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        """Initialize Phase 1 foundation + Phase 2 M01 resilience tables."""
        with self.transaction() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS foundation_migrations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    version TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO foundation_migrations (version, description, applied_at)
                VALUES (?, ?, ?);
                """,
                (
                    "0001_phase1_foundation",
                    "Phase 1 SQLite WAL foundation initialization",
                    datetime.now(UTC).isoformat(),
                ),
            )

            # Phase 2 M01 local resilience tables
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m01_ingestion_checkpoints (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    broker_symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    last_timestamp_utc TEXT NOT NULL,
                    records_count INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    UNIQUE(broker_symbol, timeframe)
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m01_rejected_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    record_type TEXT NOT NULL,
                    broker_symbol TEXT NOT NULL,
                    validity_status TEXT NOT NULL,
                    reasons_json TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_m01_rejected_symbol_time
                ON m01_rejected_records(broker_symbol, created_at DESC);
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m01_sync_outbox (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    dedup_key TEXT NOT NULL UNIQUE,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'PENDING',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    synced_at TEXT
                );
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_m01_outbox_status_time
                ON m01_sync_outbox(status, created_at ASC);
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO foundation_migrations (version, description, applied_at)
                VALUES (?, ?, ?);
                """,
                (
                    "0002_m01_market_data_buffer",
                    "Phase 2 M01 checkpoints, rejected records, and outbox buffer",
                    datetime.now(UTC).isoformat(),
                ),
            )

            # Phase 3 M02 persistent watchlists table
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m02_watchlists (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category_filter TEXT,
                    symbols_json TEXT NOT NULL,
                    pinned_symbols_json TEXT NOT NULL,
                    is_default INTEGER NOT NULL DEFAULT 0,
                    created_at_utc TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO foundation_migrations (version, description, applied_at)
                VALUES (?, ?, ?);
                """,
                (
                    "0003_m02_scanner_watchlists",
                    "Phase 3 M02 persistent custom and default watchlists",
                    datetime.now(UTC).isoformat(),
                ),
            )

            # Phase 7 M09 + M10 local offline cache/resilience tables
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m09_news_articles (
                    article_id TEXT PRIMARY KEY,
                    url_hash TEXT NOT NULL UNIQUE,
                    headline TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    published_at_utc TEXT,
                    payload_json TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m10_economic_events (
                    event_id TEXT PRIMARY KEY,
                    event_name TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    impact_level TEXT NOT NULL,
                    scheduled_at_utc TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO foundation_migrations (version, description, applied_at)
                VALUES (?, ?, ?);
                """,
                (
                    "0004_m09_m10_news_calendar",
                    "Phase 7 M09 news_articles and M10 economic_events local storage",
                    datetime.now(UTC).isoformat(),
                ),
            )

            # Phase 10 M15 Backtesting Lab local persistence
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m15_backtest_runs (
                    run_id TEXT PRIMARY KEY,
                    strategy_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'BACKTEST',
                    status TEXT NOT NULL,
                    win_rate REAL,
                    profit_factor REAL,
                    sharpe REAL,
                    expectancy REAL,
                    max_dd REAL,
                    oos_score REAL,
                    payload_json TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_m15_backtest_runs_strategy
                ON m15_backtest_runs (strategy_id, symbol, created_at_utc DESC);
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m15_strategy_validation (
                    strategy_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    validation_status TEXT NOT NULL,
                    oos_score REAL NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL,
                    PRIMARY KEY (strategy_id, symbol, timeframe)
                );
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO foundation_migrations (version, description, applied_at)
                VALUES (?, ?, ?);
                """,
                (
                    "0005_m15_backtest_lab",
                    "Phase 10 M15 backtest_runs and strategy validation persistence",
                    datetime.now(UTC).isoformat(),
                ),
            )

            # Phase 11 M16 Optuna Optimizer persistence
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m16_studies (
                    study_id TEXT PRIMARY KEY,
                    study_name TEXT NOT NULL,
                    strategy_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m16_candidates (
                    candidate_id TEXT PRIMARY KEY,
                    study_id TEXT NOT NULL,
                    strategy_id TEXT NOT NULL,
                    optimized_version TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO foundation_migrations (version, description, applied_at)
                VALUES (?, ?, ?);
                """,
                (
                    "0006_m16_optimizer",
                    "Phase 11 M16 Optuna studies and versioned candidates persistence",
                    datetime.now(UTC).isoformat(),
                ),
            )

            # Phase 12 M17 Paper Trading local persistence & restart recovery
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m17_account (
                    account_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m17_orders (
                    order_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m17_positions (
                    position_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m17_trades (
                    trade_id TEXT PRIMARY KEY,
                    strategy_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    closed_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m17_logs (
                    log_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    timestamp_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO foundation_migrations (version, description, applied_at)
                VALUES (?, ?, ?);
                """,
                (
                    "0007_m17_paper_trading",
                    "Phase 12 M17 virtual broker account, orders, positions, trades, and logs",
                    datetime.now(UTC).isoformat(),
                ),
            )

            # Phase 13 M18 Independent Risk Engine persistence
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m18_risk_state (
                    state_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m18_approvals (
                    approval_id TEXT PRIMARY KEY,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    payload_json TEXT NOT NULL,
                    approved_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m18_rejections (
                    rejection_id TEXT PRIMARY KEY,
                    blocking_rule_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    rejected_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m18_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    timestamp_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO foundation_migrations (version, description, applied_at)
                VALUES (?, ?, ?);
                """,
                (
                    "0008_m18_risk_engine",
                    "Phase 13 M18 independent risk settings, kill switch, drawdown, and audit",
                    datetime.now(UTC).isoformat(),
                ),
            )

            # Phase 14 M19 MT5 Execution local persistence
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m19_orders (
                    internal_order_id TEXT PRIMARY KEY,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m19_positions (
                    position_ticket INTEGER PRIMARY KEY,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m19_trades (
                    trade_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    closed_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m19_events (
                    event_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    timestamp_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m19_settings (
                    key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO foundation_migrations (version, description, applied_at)
                VALUES (?, ?, ?);
                """,
                (
                    "0009_m19_mt5_execution",
                    "Phase 14 M19 MT5 execution orders, positions, trades, and events",
                    datetime.now(UTC).isoformat(),
                ),
            )

            # Phase 15 M20-M24 final persistence tables
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m21_candidates (
                    model_id TEXT PRIMARY KEY,
                    role TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m23_system_logs (
                    log_id TEXT PRIMARY KEY,
                    level TEXT NOT NULL,
                    category TEXT NOT NULL,
                    symbol TEXT,
                    payload_json TEXT NOT NULL,
                    timestamp_utc TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO foundation_migrations (version, description, applied_at)
                VALUES (?, ?, ?);
                """,
                (
                    "0010_m20_m24_final",
                    "Phase 15 M21 candidates and M23 structured audit logs",
                    datetime.now(UTC).isoformat(),
                ),
            )

        self._initialized = True
        logger.info("SQLite WAL store initialized at {}", self.db_path)

    # --- M01 Checkpoints, Rejected Records & Outbox Helpers ---

    def upsert_checkpoint(
        self, broker_symbol: str, timeframe: str, last_timestamp_utc: str, records_count: int
    ) -> None:
        """Persist or update the latest ingestion checkpoint for recovery."""
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m01_ingestion_checkpoints
                    (broker_symbol, timeframe, last_timestamp_utc, records_count, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(broker_symbol, timeframe) DO UPDATE SET
                    last_timestamp_utc = excluded.last_timestamp_utc,
                    records_count = excluded.records_count,
                    updated_at = excluded.updated_at;
                """,
                (broker_symbol, timeframe, last_timestamp_utc, records_count, now),
            )

    def get_checkpoint(self, broker_symbol: str, timeframe: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT broker_symbol, timeframe, last_timestamp_utc, records_count, updated_at
                FROM m01_ingestion_checkpoints
                WHERE broker_symbol = ? AND timeframe = ?;
                """,
                (broker_symbol, timeframe),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def record_rejected(
        self,
        record_type: str,
        broker_symbol: str,
        validity_status: str,
        reasons: list[str],
        payload: dict[str, Any],
    ) -> None:
        """Persist a rejected tick/candle/symbol for debugging without silent deletion."""
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m01_rejected_records (
                    record_type, broker_symbol, validity_status,
                    reasons_json, payload_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    record_type,
                    broker_symbol,
                    validity_status,
                    json.dumps(reasons),
                    json.dumps(payload, default=str),
                    now,
                ),
            )

    def list_rejected(self, limit: int = 50) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT id, record_type, broker_symbol, validity_status, reasons_json, created_at
                FROM m01_rejected_records
                ORDER BY id DESC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def enqueue_outbox(self, event_type: str, dedup_key: str, payload: dict[str, Any]) -> bool:
        """Enqueue a persistent record in the local outbox with duplicate prevention."""
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO m01_sync_outbox
                    (event_type, dedup_key, payload_json, status, attempts, created_at)
                VALUES (?, ?, ?, 'PENDING', 0, ?);
                """,
                (event_type, dedup_key, json.dumps(payload, default=str), now),
            )
            return cursor.rowcount > 0

    def pending_outbox(self, limit: int = 100) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT id, event_type, dedup_key, payload_json, status, attempts, created_at
                FROM m01_sync_outbox
                WHERE status = 'PENDING'
                ORDER BY id ASC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def mark_outbox_synced(self, outbox_id: int) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                UPDATE m01_sync_outbox
                SET status = 'SYNCED', synced_at = ?, attempts = attempts + 1
                WHERE id = ?;
                """,
                (now, outbox_id),
            )

    # --- M02 Watchlist Persistence Helpers ---

    def list_watchlists(self) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT id, name, category_filter, symbols_json, pinned_symbols_json,
                       is_default, created_at_utc, updated_at_utc
                FROM m02_watchlists
                ORDER BY is_default DESC, created_at_utc ASC;
                """
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def upsert_watchlist(self, record: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m02_watchlists (
                    id, name, category_filter, symbols_json, pinned_symbols_json,
                    is_default, created_at_utc, updated_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    category_filter = excluded.category_filter,
                    symbols_json = excluded.symbols_json,
                    pinned_symbols_json = excluded.pinned_symbols_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (
                    record["id"],
                    record["name"],
                    record.get("category_filter"),
                    json.dumps(record.get("symbols", [])),
                    json.dumps(record.get("pinned_symbols", [])),
                    1 if record.get("is_default") else 0,
                    record["created_at_utc"],
                    record["updated_at_utc"],
                ),
            )

    def delete_watchlist(self, watchlist_id: str) -> bool:
        with self.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM m02_watchlists WHERE id = ? AND is_default = 0;",
                (watchlist_id,),
            )
            return cursor.rowcount > 0

    # --- M09 & M10 Local Resilience Helpers ---

    def upsert_news_article(self, article: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m09_news_articles (
                    article_id, url_hash, headline, source_name,
                    published_at_utc, payload_json, created_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url_hash) DO UPDATE SET
                    payload_json = excluded.payload_json;
                """,
                (
                    article["article_id"],
                    article["url_hash"],
                    article["headline"],
                    article["source_name"],
                    article.get("published_at_utc"),
                    json.dumps(article, default=str),
                    now,
                ),
            )

    def load_news_articles(self, limit: int = 200) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m09_news_articles ORDER BY created_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def upsert_economic_event(self, ev: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m10_economic_events (
                    event_id, event_name, currency, impact_level,
                    scheduled_at_utc, payload_json, updated_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (
                    ev["event_id"],
                    ev["event_name"],
                    ev["currency"],
                    ev["impact_level"],
                    ev["scheduled_at_utc"],
                    json.dumps(ev, default=str),
                    now,
                ),
            )

    def load_economic_events(self, limit: int = 500) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m10_economic_events "
                "ORDER BY scheduled_at_utc ASC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    # --- Phase 10 M15 Backtesting Helpers ---

    def upsert_backtest_run(self, run: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        metrics = run.get("metrics") or {}
        wf = run.get("walk_forward") or {}
        oos_score = wf.get("oos_score")
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m15_backtest_runs (
                    run_id, strategy_id, symbol, timeframe, mode, status,
                    win_rate, profit_factor, sharpe, expectancy, max_dd, oos_score,
                    payload_json, created_at_utc, updated_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status = excluded.status,
                    win_rate = excluded.win_rate,
                    profit_factor = excluded.profit_factor,
                    sharpe = excluded.sharpe,
                    expectancy = excluded.expectancy,
                    max_dd = excluded.max_dd,
                    oos_score = excluded.oos_score,
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (
                    run["run_id"],
                    run["strategy_id"],
                    run["symbol"],
                    run["timeframe"],
                    run.get("mode", "BACKTEST"),
                    run["status"],
                    metrics.get("win_rate"),
                    metrics.get("profit_factor"),
                    metrics.get("sharpe_ratio"),
                    metrics.get("expectancy"),
                    metrics.get("max_drawdown_pct"),
                    oos_score,
                    json.dumps(run, default=str),
                    run.get("created_at_utc", now),
                    now,
                ),
            )

    def get_backtest_run(self, run_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT payload_json FROM m15_backtest_runs WHERE run_id = ?;",
                (run_id,),
            ).fetchone()
            return json.loads(row["payload_json"]) if row else None
        finally:
            conn.close()

    def list_backtest_runs(
        self, limit: int = 50, strategy_id: str | None = None
    ) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            if strategy_id:
                rows = conn.execute(
                    "SELECT payload_json FROM m15_backtest_runs "
                    "WHERE strategy_id = ? ORDER BY created_at_utc DESC LIMIT ?;",
                    (strategy_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM m15_backtest_runs "
                    "ORDER BY created_at_utc DESC LIMIT ?;",
                    (limit,),
                ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def upsert_strategy_validation(self, record: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m15_strategy_validation (
                    strategy_id, symbol, timeframe, validation_status,
                    oos_score, payload_json, updated_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(strategy_id, symbol, timeframe) DO UPDATE SET
                    validation_status = excluded.validation_status,
                    oos_score = excluded.oos_score,
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (
                    record["strategy_id"],
                    record["symbol"],
                    record["timeframe"],
                    record["validation_status"],
                    float(record.get("oos_score", 0.0)),
                    json.dumps(record, default=str),
                    now,
                ),
            )

    def list_strategy_validations(self, limit: int = 200) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m15_strategy_validation "
                "ORDER BY updated_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    # --- Phase 11 M16 Optimizer Helpers ---

    def upsert_optimizer_study(self, study: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        cfg = study.get("config") or {}
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m16_studies (
                    study_id, study_name, strategy_id, symbol, timeframe,
                    status, payload_json, updated_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(study_id) DO UPDATE SET
                    status = excluded.status,
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (
                    study["study_id"],
                    study.get("study_name", study["study_id"]),
                    cfg.get("strategy_id", ""),
                    cfg.get("symbol", ""),
                    cfg.get("timeframe", ""),
                    study.get("status", "CREATED"),
                    json.dumps(study, default=str),
                    now,
                ),
            )

    def get_optimizer_study(self, study_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT payload_json FROM m16_studies WHERE study_id = ?;",
                (study_id,),
            ).fetchone()
            return json.loads(row["payload_json"]) if row else None
        finally:
            conn.close()

    def list_optimizer_studies(self, limit: int = 50) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m16_studies ORDER BY updated_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def upsert_optimizer_candidate(self, cand: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m16_candidates (
                    candidate_id, study_id, strategy_id, optimized_version,
                    status, payload_json, updated_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(candidate_id) DO UPDATE SET
                    status = excluded.status,
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (
                    cand["candidate_id"],
                    cand["study_id"],
                    cand["strategy_id"],
                    cand["optimized_version"],
                    cand["status"],
                    json.dumps(cand, default=str),
                    now,
                ),
            )

    def list_optimizer_candidates(self, limit: int = 200) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m16_candidates ORDER BY updated_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    # --- Phase 12 M17 Paper Trading Helpers ---

    def upsert_paper_account(self, acct: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m17_account (account_id, payload_json, updated_at_utc)
                VALUES (?, ?, ?)
                ON CONFLICT(account_id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (acct.get("account_id", "virtual_default"), json.dumps(acct, default=str), now),
            )

    def load_paper_account(self, account_id: str = "virtual_default") -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT payload_json FROM m17_account WHERE account_id = ?;",
                (account_id,),
            ).fetchone()
            return json.loads(row["payload_json"]) if row else None
        finally:
            conn.close()

    def upsert_paper_order(self, order: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m17_orders (order_id, status, payload_json, updated_at_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    status = excluded.status,
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (order["order_id"], order["status"], json.dumps(order, default=str), now),
            )

    def list_paper_orders(self, limit: int = 500) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m17_orders ORDER BY updated_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def upsert_paper_position(self, pos: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m17_positions (position_id, status, payload_json, updated_at_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(position_id) DO UPDATE SET
                    status = excluded.status,
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (pos["position_id"], pos["status"], json.dumps(pos, default=str), now),
            )

    def list_paper_positions(self, limit: int = 500) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m17_positions ORDER BY updated_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def upsert_paper_trade(self, trade: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO m17_trades
                    (trade_id, strategy_id, payload_json, closed_at_utc)
                VALUES (?, ?, ?, ?);
                """,
                (
                    trade["trade_id"],
                    trade["strategy_id"],
                    json.dumps(trade, default=str),
                    trade["closed_at_utc"],
                ),
            )

    def list_paper_trades(self, limit: int = 1000) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m17_trades ORDER BY closed_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def upsert_paper_log(self, log: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO m17_logs (log_id, payload_json, timestamp_utc)
                VALUES (?, ?, ?);
                """,
                (log["log_id"], json.dumps(log, default=str), log["timestamp_utc"]),
            )

    def list_paper_logs(self, limit: int = 200) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m17_logs ORDER BY timestamp_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    # --- Phase 13 M18 Independent Risk Engine Helpers ---

    def _save_risk_kv(self, key: str, payload: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m18_risk_state (state_key, payload_json, updated_at_utc)
                VALUES (?, ?, ?)
                ON CONFLICT(state_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (key, json.dumps(payload, default=str), now),
            )

    def _load_risk_kv(self, key: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT payload_json FROM m18_risk_state WHERE state_key = ?;",
                (key,),
            ).fetchone()
            return json.loads(row["payload_json"]) if row else None
        finally:
            conn.close()

    def save_capital_profile(self, venue: str, payload: dict[str, Any]) -> None:
        """Persist an independent manual planning profile using existing M18 state storage."""
        self._save_risk_kv(f"capital_profile_v1:{venue}", payload)

    def load_capital_profile(self, venue: str) -> dict[str, Any] | None:
        return self._load_risk_kv(f"capital_profile_v1:{venue}")

    def save_risk_settings(self, payload: dict[str, Any]) -> None:
        self._save_risk_kv("settings", payload)

    def load_risk_settings(self) -> dict[str, Any] | None:
        return self._load_risk_kv("settings")

    def save_risk_kill_switch(self, payload: dict[str, Any]) -> None:
        self._save_risk_kv("kill_switch", payload)

    def load_risk_kill_switch(self) -> dict[str, Any] | None:
        return self._load_risk_kv("kill_switch")

    def save_risk_drawdown(self, payload: dict[str, Any]) -> None:
        self._save_risk_kv("drawdown", payload)

    def load_risk_drawdown(self) -> dict[str, Any] | None:
        return self._load_risk_kv("drawdown")

    def append_risk_approval(self, payload: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO m18_approvals
                    (approval_id, idempotency_key, payload_json, approved_at_utc)
                VALUES (?, ?, ?, ?);
                """,
                (
                    payload["approval_id"],
                    payload["idempotency_key"],
                    json.dumps(payload, default=str),
                    payload["approved_at_utc"],
                ),
            )

    def list_risk_approvals(self, limit: int = 100) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m18_approvals ORDER BY approved_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def append_risk_rejection(self, payload: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO m18_rejections
                    (rejection_id, blocking_rule_id, payload_json, rejected_at_utc)
                VALUES (?, ?, ?, ?);
                """,
                (
                    payload["rejection_id"],
                    payload["blocking_rule_id"],
                    json.dumps(payload, default=str),
                    payload["rejected_at_utc"],
                ),
            )

    def list_risk_rejections(self, limit: int = 100) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m18_rejections ORDER BY rejected_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def append_risk_audit(self, payload: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m18_audit (event_type, payload_json, timestamp_utc)
                VALUES (?, ?, ?);
                """,
                (
                    payload.get("event_type", "RISK_EVENT"),
                    json.dumps(payload, default=str),
                    payload.get("timestamp_utc", datetime.now(UTC).isoformat()),
                ),
            )

    # --- Phase 14 M19 MT5 Execution Helpers ---

    def save_execution_settings(self, payload: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m19_settings (key, payload_json, updated_at_utc)
                VALUES ('default', ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (json.dumps(payload, default=str), now),
            )

    def load_execution_settings(self) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT payload_json FROM m19_settings WHERE key = 'default';"
            ).fetchone()
            return json.loads(row["payload_json"]) if row else None
        finally:
            conn.close()

    def upsert_execution_order(self, payload: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m19_orders
                    (internal_order_id, idempotency_key, payload_json, updated_at_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(internal_order_id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (
                    payload["internal_order_id"],
                    payload["idempotency_key"],
                    json.dumps(payload, default=str),
                    now,
                ),
            )

    def list_execution_orders(self, limit: int = 500) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m19_orders ORDER BY updated_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def upsert_execution_position(self, payload: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m19_positions (position_ticket, status, payload_json, updated_at_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(position_ticket) DO UPDATE SET
                    status = excluded.status,
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (
                    int(payload["position_ticket"]),
                    payload.get("status", "OPEN"),
                    json.dumps(payload, default=str),
                    now,
                ),
            )

    def list_execution_positions(self, limit: int = 500) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m19_positions ORDER BY updated_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def upsert_execution_trade(self, payload: dict[str, Any]) -> None:
        ticket = payload.get("position_ticket")
        serialized = json.dumps(payload, default=str)
        with self.transaction() as conn:
            if ticket is not None and int(ticket or 0) > 0:
                existing = conn.execute(
                    """
                    SELECT trade_id FROM m19_trades
                    WHERE CAST(json_extract(payload_json, '$.position_ticket') AS INTEGER) = ?
                    LIMIT 1;
                    """,
                    (int(ticket),),
                ).fetchone()
                if existing is not None:
                    conn.execute(
                        """
                        UPDATE m19_trades
                        SET payload_json = ?, closed_at_utc = ?
                        WHERE trade_id = ?;
                        """,
                        (serialized, payload["closed_at_utc"], existing["trade_id"]),
                    )
                    return
            conn.execute(
                """
                INSERT OR IGNORE INTO m19_trades (trade_id, payload_json, closed_at_utc)
                VALUES (?, ?, ?);
                """,
                (
                    payload["trade_id"],
                    serialized,
                    payload["closed_at_utc"],
                ),
            )

    def list_execution_trades(self, limit: int = 500) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m19_trades ORDER BY closed_at_utc DESC LIMIT ?;",
                (max(limit * 2, limit),),
            ).fetchall()
            seen_tickets: set[int] = set()
            deduped: list[dict[str, Any]] = []
            for r in rows:
                item = json.loads(r["payload_json"])
                ticket = item.get("position_ticket")
                if ticket is not None and int(ticket or 0) > 0:
                    t_int = int(ticket)
                    if t_int in seen_tickets:
                        continue
                    seen_tickets.add(t_int)
                deduped.append(item)
                if len(deduped) >= limit:
                    break
            return deduped
        finally:
            conn.close()

    def append_execution_event(self, payload: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO m19_events (event_id, payload_json, timestamp_utc)
                VALUES (?, ?, ?);
                """,
                (
                    payload["event_id"],
                    json.dumps(payload, default=str),
                    payload["timestamp_utc"],
                ),
            )

    # --- Phase 15 M21 & M23 Helpers ---

    def upsert_m21_candidate(self, payload: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO m21_candidates (model_id, role, payload_json, updated_at_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(model_id) DO UPDATE SET
                    role = excluded.role,
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (payload["model_id"], payload["role"], json.dumps(payload, default=str), now),
            )

    def list_m21_candidates(self, limit: int = 100) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m21_candidates ORDER BY updated_at_utc DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def append_m23_log(self, payload: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO m23_system_logs
                    (log_id, level, category, symbol, payload_json, timestamp_utc)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    payload["log_id"],
                    payload["level"],
                    payload["category"],
                    payload.get("symbol"),
                    json.dumps(payload, default=str),
                    payload["timestamp_utc"],
                ),
            )

    def query_m23_logs(
        self,
        category: str | None = None,
        level: str | None = None,
        symbol: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            clauses: list[str] = []
            params: list[Any] = []
            if category:
                clauses.append("category = ?")
                params.append(category.upper())
            if level:
                clauses.append("level = ?")
                params.append(level.upper())
            if symbol:
                clauses.append("symbol = ?")
                params.append(symbol.upper())
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(limit)
            rows = conn.execute(
                f"SELECT payload_json FROM m23_system_logs {where_sql} "
                "ORDER BY timestamp_utc DESC LIMIT ?;",
                params,
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def health_check(self) -> dict[str, Any]:
        """Verify SQLite connectivity, WAL mode, and database integrity."""
        try:
            conn = self._connect()
            try:
                journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
                integrity = conn.execute("PRAGMA quick_check;").fetchone()[0]
                migration_count = conn.execute(
                    "SELECT COUNT(*) FROM foundation_migrations;"
                ).fetchone()[0]
                outbox_pending = conn.execute(
                    "SELECT COUNT(*) FROM m01_sync_outbox WHERE status = 'PENDING';"
                ).fetchone()[0]
            finally:
                conn.close()

            is_healthy = str(integrity).lower() == "ok"
            return {
                "status": "connected" if is_healthy else "degraded",
                "path": str(self.db_path),
                "journal_mode": str(journal_mode),
                "integrity_check": str(integrity),
                "migrations_applied": int(migration_count),
                "outbox_pending": int(outbox_pending),
            }
        except Exception as exc:
            logger.error("SQLite health check failed: {}", exc)
            return {
                "status": "error",
                "path": str(self.db_path),
                "error": str(exc),
            }

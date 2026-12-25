"""Isolated SQLite storage for Binance Spot & Futures accounts, orders, positions, and trades.

Never shares or mixes rows with MT5 tables (`m19_trades`, `mt5_synced_deals`).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from app.execution.exchange_models import (
    ExchangeAccountSummary,
    ExchangeOrderRecord,
    ExchangePositionRecord,
    ExchangeReconciliationResult,
    ExchangeTradeRecord,
    ExchangeVenue,
)


class ExchangeExecutionStore:
    def __init__(self, sqlite_store: Any) -> None:
        self.sqlite = sqlite_store
        self._ready = False

    def ensure_db(self) -> None:
        if self.sqlite is None or self._ready:
            return
        try:
            conn = self.sqlite._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS exch_account_snapshots (
                        venue TEXT PRIMARY KEY,
                        environment TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS exch_orders (
                        internal_order_id TEXT PRIMARY KEY,
                        venue TEXT NOT NULL,
                        environment TEXT NOT NULL,
                        exchange_order_id TEXT,
                        symbol TEXT NOT NULL,
                        status TEXT NOT NULL,
                        test_only INTEGER NOT NULL DEFAULT 1,
                        payload_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_exch_ord_venue ON exch_orders(venue, symbol);
                    CREATE TABLE IF NOT EXISTS exch_positions (
                        venue TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        position_side TEXT NOT NULL,
                        environment TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL,
                        PRIMARY KEY (venue, symbol, position_side)
                    );
                    CREATE TABLE IF NOT EXISTS exch_trades (
                        venue TEXT NOT NULL,
                        trade_id TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        environment TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        executed_at_utc TEXT NOT NULL,
                        PRIMARY KEY (venue, trade_id)
                    );
                    CREATE INDEX IF NOT EXISTS idx_exch_trd_venue ON exch_trades(venue, executed_at_utc DESC);
                    CREATE TABLE IF NOT EXISTS exch_reconciliation_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        venue TEXT NOT NULL,
                        environment TEXT NOT NULL,
                        status TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        reconciled_at_utc TEXT NOT NULL
                    );
                    """
                )
            finally:
                conn.close()
            self._ready = True
        except Exception as exc:
            logger.warning("ExchangeExecutionStore init warning: {}", exc)

    def save_account_snapshot(self, snap: ExchangeAccountSummary) -> None:
        self.ensure_db()
        if not self._ready:
            return
        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO exch_account_snapshots (venue, environment, payload_json, updated_at_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(venue) DO UPDATE SET
                    environment = excluded.environment,
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (snap.venue.value, snap.environment.value, json.dumps(snap.model_dump(mode="json")), datetime.now(UTC).isoformat()),
            )

    def load_account_snapshot(self, venue: ExchangeVenue) -> ExchangeAccountSummary | None:
        self.ensure_db()
        if not self._ready:
            return None
        conn = self.sqlite._connect()
        try:
            row = conn.execute(
                "SELECT payload_json FROM exch_account_snapshots WHERE venue = ?;",
                (venue.value,),
            ).fetchone()
            return ExchangeAccountSummary(**json.loads(row["payload_json"])) if row else None
        finally:
            conn.close()

    def upsert_order(self, order: ExchangeOrderRecord) -> None:
        self.ensure_db()
        if not self._ready:
            return
        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO exch_orders (
                    internal_order_id, venue, environment, exchange_order_id, symbol, status, test_only, payload_json, updated_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(internal_order_id) DO UPDATE SET
                    exchange_order_id = excluded.exchange_order_id,
                    status = excluded.status,
                    payload_json = excluded.payload_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (
                    order.internal_order_id,
                    order.venue.value,
                    order.environment.value,
                    order.exchange_order_id,
                    order.symbol,
                    order.status,
                    1 if order.test_only else 0,
                    json.dumps(order.model_dump(mode="json")),
                    order.updated_at_utc,
                ),
            )

    def list_orders(self, venue: ExchangeVenue, limit: int = 200) -> list[ExchangeOrderRecord]:
        self.ensure_db()
        if not self._ready:
            return []
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM exch_orders WHERE venue = ? ORDER BY updated_at_utc DESC LIMIT ?;",
                (venue.value, limit),
            ).fetchall()
            return [ExchangeOrderRecord(**json.loads(r["payload_json"])) for r in rows]
        finally:
            conn.close()

    def replace_positions(self, venue: ExchangeVenue, positions: list[ExchangePositionRecord]) -> None:
        self.ensure_db()
        if not self._ready:
            return
        now = datetime.now(UTC).isoformat()
        with self.sqlite.transaction() as conn:
            conn.execute("DELETE FROM exch_positions WHERE venue = ?;", (venue.value,))
            for p in positions:
                conn.execute(
                    """
                    INSERT INTO exch_positions (venue, symbol, position_side, environment, payload_json, updated_at_utc)
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (
                        venue.value,
                        p.symbol,
                        p.position_side,
                        p.environment.value,
                        json.dumps(p.model_dump(mode="json")),
                        now,
                    ),
                )

    def list_positions(self, venue: ExchangeVenue) -> list[ExchangePositionRecord]:
        self.ensure_db()
        if not self._ready:
            return []
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM exch_positions WHERE venue = ? ORDER BY symbol ASC;",
                (venue.value,),
            ).fetchall()
            return [ExchangePositionRecord(**json.loads(r["payload_json"])) for r in rows]
        finally:
            conn.close()

    def upsert_trades(self, trades: list[ExchangeTradeRecord]) -> None:
        self.ensure_db()
        if not self._ready or not trades:
            return
        with self.sqlite.transaction() as conn:
            for t in trades:
                conn.execute(
                    """
                    INSERT INTO exch_trades (venue, trade_id, symbol, environment, payload_json, executed_at_utc)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(venue, trade_id) DO UPDATE SET payload_json = excluded.payload_json;
                    """,
                    (
                        t.venue.value,
                        t.trade_id,
                        t.symbol,
                        t.environment.value,
                        json.dumps(t.model_dump(mode="json")),
                        t.executed_at_utc,
                    ),
                )

    def list_trades(self, venue: ExchangeVenue, limit: int = 200) -> list[ExchangeTradeRecord]:
        self.ensure_db()
        if not self._ready:
            return []
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM exch_trades WHERE venue = ? ORDER BY executed_at_utc DESC LIMIT ?;",
                (venue.value, limit),
            ).fetchall()
            return [ExchangeTradeRecord(**json.loads(r["payload_json"])) for r in rows]
        finally:
            conn.close()

    def append_reconciliation(self, rec: ExchangeReconciliationResult) -> None:
        self.ensure_db()
        if not self._ready:
            return
        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO exch_reconciliation_events (venue, environment, status, payload_json, reconciled_at_utc)
                VALUES (?, ?, ?, ?, ?);
                """,
                (
                    rec.venue.value,
                    rec.environment.value,
                    rec.status,
                    json.dumps(rec.model_dump(mode="json")),
                    rec.reconciled_at_utc,
                ),
            )

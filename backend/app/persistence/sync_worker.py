"""M24 Supabase Synchronization Engine using SQLite Outbox Pattern."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore

ALLOWED_SYNC_EVENT_TYPES = {
    "ORDER",
    "TRADE",
    "POSITION",
    "SIGNAL",
    "STRATEGY_CONFIG",
    "BACKTEST",
    "PORTFOLIO",
    "MODEL_VERSION",
    "AUDIT_LOG",
    "SNAPSHOT",
}


class SupabaseSyncEngine:
    """Asynchronous SQLite-outbox -> Supabase sync worker with offline buffering."""

    def __init__(
        self,
        sqlite_store: SQLiteStore,
        supabase_store: SupabaseStore,
        sync_interval_seconds: float = 15.0,
    ) -> None:
        self.sqlite = sqlite_store
        self.supabase = supabase_store
        self.sync_interval_seconds = sync_interval_seconds
        self.last_sync_utc: str | None = None
        self.last_error: str | None = None
        self.synced_count: int = 0
        self.failed_count: int = 0
        self._task: asyncio.Task[Any] | None = None
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._sync_loop())
        self._started = True
        logger.info(
            "M24 SupabaseSyncEngine started (supabase_configured={})",
            self.supabase.is_configured,
        )

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
        self._started = False
        logger.info("M24 SupabaseSyncEngine stopped")

    def enqueue_event(
        self,
        event_type: str,
        dedup_key: str,
        payload: dict[str, Any],
    ) -> bool:
        """Buffer persistent record in SQLite outbox; blocks high-frequency ticks."""
        et = event_type.upper()
        if "TICK" in et or et not in ALLOWED_SYNC_EVENT_TYPES:
            return False
        return self.sqlite.enqueue_outbox(event_type=et, dedup_key=dedup_key, payload=payload)

    async def _sync_loop(self) -> None:
        while True:
            try:
                await self.process_outbox_batch(limit=50)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.last_error = str(exc)
                logger.debug("M24 sync loop warning: {}", exc)
            await asyncio.sleep(self.sync_interval_seconds)

    async def process_outbox_batch(self, limit: int = 50) -> dict[str, Any]:
        """Process pending SQLite outbox items idempotently when Supabase is available."""
        pending = self.sqlite.pending_outbox(limit=limit)
        if not pending:
            return {"processed": 0, "synced": 0, "pending": 0, "status": "IDLE"}

        if not self.supabase.is_configured or self.supabase.database_client is None:
            return {
                "processed": 0,
                "synced": 0,
                "pending": len(pending),
                "status": "OFFLINE_BUFFERED_LOCAL",
            }

        synced_now = 0
        failed_now = 0
        client = self.supabase.database_client

        for item in pending:
            oid = int(item["id"])
            et = str(item["event_type"])
            table = self._target_table(et)
            try:
                payload = json.loads(item["payload_json"])
                await asyncio.to_thread(
                    lambda t=table, p=payload: client.table(t).upsert(p).execute()
                )
                self.sqlite.mark_outbox_synced(oid)
                synced_now += 1
                self.synced_count += 1
            except Exception as exc:
                failed_now += 1
                self.failed_count += 1
                self.last_error = str(exc)
                self.sqlite.mark_outbox_failed(oid, str(exc))

        self.last_sync_utc = datetime.now(UTC).isoformat()
        return {
            "processed": len(pending),
            "synced": synced_now,
            "failed": failed_now,
            "pending": len(self.sqlite.pending_outbox(limit=500)),
            "status": "SYNCED" if failed_now == 0 else "PARTIAL_RETRY_QUEUED",
        }

    @staticmethod
    def _target_table(event_type: str) -> str:
        mapping = {
            "ORDER": "orders",
            "TRADE": "trades",
            "SIGNAL": "signals",
            "BACKTEST": "backtest_runs",
            "MODEL_VERSION": "ml_models",
            "AUDIT_LOG": "system_logs",
            "STRATEGY_CONFIG": "strategies",
        }
        return mapping.get(event_type, "system_logs")

    def status(self) -> dict[str, Any]:
        pending = self.sqlite.pending_outbox(limit=500)
        return {
            "supabase_configured": self.supabase.is_configured,
            "pending_outbox_count": len(pending),
            "synced_count": self.synced_count,
            "failed_count": self.failed_count,
            "last_sync_utc": self.last_sync_utc,
            "last_error": self.last_error,
            "high_freq_ticks_blocked": True,
        }

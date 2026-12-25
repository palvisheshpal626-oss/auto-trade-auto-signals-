"""Tests for Tier 1-4 Storage Foundations (SQLite, DuckDB, Redis, Supabase)."""

from pathlib import Path

import pytest

from app.persistence.duckdb_store import DuckDBStore
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore


def test_sqlite_wal_transactions_and_integrity(tmp_path: Path) -> None:
    db_path = tmp_path / "sqlite" / "foundation.db"
    store = SQLiteStore(db_path=db_path)
    store.initialize()

    health = store.health_check()
    assert health["status"] == "connected"
    assert health["journal_mode"].lower() == "wal"
    assert health["integrity_check"].lower() == "ok"
    assert health["migrations_applied"] == 10

    # Verify rollback on exception inside transaction
    with pytest.raises(RuntimeError):
        with store.transaction() as conn:
            conn.execute(
                "INSERT INTO foundation_migrations (version, description, applied_at) "
                "VALUES (?, ?, ?)",
                ("9999_rollback_test", "Should roll back", "2026-01-01T00:00:00Z"),
            )
            raise RuntimeError("Force rollback")

    health_after = store.health_check()
    assert health_after["migrations_applied"] == 10


def test_duckdb_initialization_and_health(tmp_path: Path) -> None:
    duckdb_path = tmp_path / "duckdb" / "research.duckdb"
    parquet_dir = tmp_path / "parquet"
    store = DuckDBStore(db_path=duckdb_path, parquet_dir=parquet_dir)
    store.initialize()

    assert duckdb_path.exists()
    assert parquet_dir.is_dir()

    health = store.health_check()
    assert health["status"] == "connected"
    assert "version" in health


@pytest.mark.asyncio
async def test_redis_unavailable_degrades_gracefully() -> None:
    # Port 6399 is unused; verify fast non-blocking failure
    store = RedisStore(url="redis://127.0.0.1:6399/0", enabled=True)
    await store.connect()
    try:
        health = await store.health_check()
        assert health["status"] == "unavailable"
        assert health["configured"] is True
    finally:
        await store.close()


def test_supabase_unconfigured_state() -> None:
    store = SupabaseStore(url="", service_role_key="")
    store.initialize()
    assert store.database_client is None
    assert store.storage_client is None

    health = store.health_check()
    assert health["status"] == "not_configured"
    assert health["configured"] is False

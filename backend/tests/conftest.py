"""Isolated test infrastructure: per-test temporary SQLite, DuckDB, and Parquet paths."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import get_settings


@pytest.fixture(autouse=True)
def isolated_test_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Ensure no test ever reads or mutates the live trading_system.db or real M18 state."""
    db_file = tmp_path / "test_trading_system.db"
    duck_file = tmp_path / "test_research.duckdb"
    pq_dir = tmp_path / "parquet"
    pq_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("SQLITE_PATH", str(db_file))
    monkeypatch.setenv("DUCKDB_PATH", str(duck_file))
    monkeypatch.setenv("PARQUET_DIR", str(pq_dir))
    monkeypatch.setenv("REDIS_ENABLED", "false")

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()

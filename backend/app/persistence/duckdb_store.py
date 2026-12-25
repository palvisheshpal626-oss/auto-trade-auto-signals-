"""Tier 2 Analytical Store: DuckDB + local Parquet research directory."""

from pathlib import Path
from typing import Any

import duckdb
from loguru import logger


class DuckDBStore:
    """Manages the local analytical DuckDB instance separate from transactional SQLite."""

    def __init__(self, db_path: Path, parquet_dir: Path) -> None:
        self.db_path = db_path
        self.parquet_dir = parquet_dir

    def initialize(self) -> None:
        """Ensure DuckDB database file and Parquet research directory are ready."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.parquet_dir.mkdir(parents=True, exist_ok=True)
        with duckdb.connect(str(self.db_path)) as conn:
            conn.execute("SELECT 1;")
        logger.info(
            "DuckDB analytical store initialized at {} (Parquet dir: {})",
            self.db_path,
            self.parquet_dir,
        )

    def health_check(self) -> dict[str, Any]:
        """Verify DuckDB connectivity and report storage locations."""
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self.parquet_dir.mkdir(parents=True, exist_ok=True)
            with duckdb.connect(str(self.db_path)) as conn:
                version_row = conn.execute("SELECT version();").fetchone()
                probe_row = conn.execute("SELECT 1 AS ok;").fetchone()

            return {
                "status": "connected" if probe_row and probe_row[0] == 1 else "error",
                "version": str(version_row[0]) if version_row else "unknown",
                "path": str(self.db_path),
                "parquet_dir": str(self.parquet_dir),
            }
        except Exception as exc:
            logger.error("DuckDB health check failed: {}", exc)
            return {
                "status": "error",
                "path": str(self.db_path),
                "parquet_dir": str(self.parquet_dir),
                "error": str(exc),
            }

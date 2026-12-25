"""M23 Structured Logging & Persistent Audit Service with Secret Redaction."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from app.core.logging import get_audit_logger
from app.persistence.sqlite_store import SQLiteStore

REDACT_KEYS = ("password", "api_key", "service_role_key", "secret", "token", "signature")


def _redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: ("***REDACTED***" if any(rk in k.lower() for rk in REDACT_KEYS) else _redact(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_redact(x) for x in obj]
    return obj


class AuditLogService:
    """Centralized structured audit & searchable system-log store (M23)."""

    def __init__(self, sqlite_store: SQLiteStore) -> None:
        self.sqlite = sqlite_store
        self._slogger = get_audit_logger("M23_AUDIT")

    def record(
        self,
        *,
        category: str,
        event_type: str,
        message: str,
        level: str = "INFO",
        symbol: str | None = None,
        correlation_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        safe_details = _redact(details or {})
        entry = {
            "log_id": f"log_{uuid.uuid4().hex[:12]}",
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "level": level.upper(),
            "category": category.upper(),
            "event_type": event_type.upper(),
            "symbol": symbol,
            "correlation_id": correlation_id or f"cor_{uuid.uuid4().hex[:8]}",
            "message": message,
            "details": safe_details,
        }
        try:
            self._slogger.info(
                event_type,
                category=entry["category"],
                level=entry["level"],
                symbol=symbol,
                correlation_id=entry["correlation_id"],
            )
            self.sqlite.append_m23_log(entry)
        except Exception as exc:
            # Logging failure must never crash the trading system
            logger.debug("M23 log persistence skipped: {}", exc)
        return entry

    def query(
        self,
        category: str | None = None,
        level: str | None = None,
        symbol: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        return self.sqlite.query_m23_logs(
            category=category, level=level, symbol=symbol, limit=limit
        )

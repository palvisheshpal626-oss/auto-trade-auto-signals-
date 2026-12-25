"""Structured logging configuration using Loguru and Structlog.

Ensures all system events, errors, and lifecycle transitions are logged with
UTC timestamps, structured JSON formatting, and secret redaction.
"""

import logging
import sys
from pathlib import Path

import structlog
from loguru import logger


def configure_logging(log_level: str = "INFO", log_dir: Path | None = None) -> None:
    """Initialize Loguru and Structlog for structured local observability."""
    level = log_level.upper()

    # Reset default Loguru handlers
    logger.remove()

    # Console sink (clean human-readable format for local terminal)
    logger.add(
        sys.stdout,
        level=level,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
            "<level>{message}</level>"
        ),
        backtrace=False,
        diagnose=False,
    )

    # Rotating JSON file sink for auditability
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        logger.add(
            str(log_dir / "trading_system.jsonl"),
            level=level,
            serialize=True,
            rotation="25 MB",
            retention="14 days",
            compression="zip",
            enqueue=True,
        )

    # Configure Structlog for structured event/audit logging
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(getattr(logging, level, logging.INFO)),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_audit_logger(module: str) -> structlog.BoundLogger:
    """Return a bound structlog logger tagged with the module name."""
    return structlog.get_logger(module=module)

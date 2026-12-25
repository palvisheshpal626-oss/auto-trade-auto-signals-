"""Centralized exception types and FastAPI exception handlers."""

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from loguru import logger


class TradingSystemError(Exception):
    """Base exception for all domain and infrastructure errors."""

    def __init__(
        self,
        message: str,
        code: str = "TRADING_SYSTEM_ERROR",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: dict | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class ServiceUnavailableError(TradingSystemError):
    """Raised when an external or local dependency is unavailable."""

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(
            message=message,
            code="SERVICE_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            details=details,
        )


class MT5ConnectionError(TradingSystemError):
    """Raised when MetaTrader 5 terminal IPC connection fails."""

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(
            message=message,
            code="MT5_CONNECTION_ERROR",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            details=details,
        )


class StorageError(TradingSystemError):
    """Raised when local or cloud storage operations fail."""

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(
            message=message,
            code="STORAGE_ERROR",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            details=details,
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach centralized exception handlers to the FastAPI application."""

    @app.exception_handler(TradingSystemError)
    async def handle_trading_system_error(
        request: Request, exc: TradingSystemError
    ) -> JSONResponse:
        trace_id = str(uuid4())
        logger.error(
            "TradingSystemError | trace_id={} code={} path={} message={}",
            trace_id,
            exc.code,
            request.url.path,
            exc.message,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                    "trace_id": trace_id,
                    "timestamp_utc": datetime.now(UTC).isoformat(),
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        trace_id = str(uuid4())
        logger.exception(
            "Unhandled exception | trace_id={} path={}",
            trace_id,
            request.url.path,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "An unexpected internal error occurred.",
                    "trace_id": trace_id,
                    "timestamp_utc": datetime.now(UTC).isoformat(),
                }
            },
        )

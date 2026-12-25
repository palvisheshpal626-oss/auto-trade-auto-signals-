"""Tier 4 Cloud Persistence: Backend-only Supabase PostgreSQL & Storage client.

Strictly backend-only. Never expose SUPABASE_SERVICE_ROLE_KEY to frontend code.
Supabase Auth is intentionally NOT used (single-operator personal system).
"""

from typing import Any
from urllib.parse import urlparse

from loguru import logger
from supabase import Client, create_client


class SupabaseStore:
    """Centralized Supabase database and storage client wrapper."""

    def __init__(self, url: str, service_role_key: str) -> None:
        self.url = url.strip()
        self._service_role_key = service_role_key.strip()
        self._client: Client | None = None

    @property
    def is_configured(self) -> bool:
        return bool(self.url and self._service_role_key)

    def _validate_url(self) -> bool:
        parsed = urlparse(self.url)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)

    def initialize(self) -> None:
        """Initialize the Supabase client if credentials are provided."""
        if not self.is_configured:
            logger.warning(
                "Supabase credentials not configured. Continuing in local-only mode "
                "(set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env when ready)."
            )
            return

        if not self._validate_url():
            logger.error("Invalid SUPABASE_URL format.")
            return

        try:
            self._client = create_client(self.url, self._service_role_key)
            logger.info("Supabase client initialized (backend-only).")
        except Exception as exc:
            logger.error("Failed to initialize Supabase client: {}", exc)
            self._client = None

    @property
    def database_client(self) -> Client | None:
        """Return the Supabase client for PostgreSQL/PostgREST operations."""
        return self._client

    @property
    def storage_client(self) -> Any | None:
        """Return the Supabase Storage client for chart PNGs and model artifacts."""
        if self._client is None:
            return None
        return self._client.storage

    def health_check(self) -> dict[str, Any]:
        """Validate Supabase configuration and connectivity without exposing secrets."""
        if not self.is_configured:
            return {
                "status": "not_configured",
                "configured": False,
                "url_present": bool(self.url),
                "service_role_key_present": bool(self._service_role_key),
                "note": "Pending SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env.",
            }

        if not self._validate_url():
            return {
                "status": "invalid_config",
                "configured": False,
                "error": "SUPABASE_URL must be a valid http(s) URL.",
            }

        if self._client is None:
            self.initialize()

        if self._client is None:
            return {
                "status": "error",
                "configured": True,
                "error": "Client initialization failed.",
            }

        try:
            buckets = self._client.storage.list_buckets()
            return {
                "status": "connected",
                "configured": True,
                "storage_buckets_count": len(buckets) if buckets is not None else 0,
            }
        except Exception as exc:
            logger.warning("Supabase connectivity check failed: {}", exc)
            return {
                "status": "unreachable",
                "configured": True,
                "error": str(exc),
            }

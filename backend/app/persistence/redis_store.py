"""Tier 1 Local Cache: Redis adapter with M01 caching, Pub/Sub, and graceful degradation."""

import json
import time
from typing import Any

import redis.asyncio as aioredis
from loguru import logger

# Canonical M01 & M02 Redis key & channel conventions
KEY_MT5_STATUS = "aits:mt5:status"
KEY_SYMBOLS_CATALOG = "aits:symbols:catalog"
KEY_MARKET_HEALTH = "aits:market:health"
KEY_TICK_PREFIX = "aits:tick:latest:"
CHANNEL_TICK_STREAM = "aits:stream:ticks"

KEY_SCANNER_STATUS = "aits:scanner:status"
KEY_SCANNER_OVERVIEW = "aits:scanner:overview"
KEY_SCANNER_RANKED = "aits:scanner:ranked"
KEY_SCANNER_WATCHLISTS = "aits:scanner:watchlists"
CHANNEL_SCANNER_EVENTS = "aits:stream:scanner"

KEY_NEWS_LATEST = "aits:news:latest"
KEY_NEWS_HEALTH = "aits:news:source_health"
KEY_MACRO_EVENTS = "aits:macro:events"
KEY_MACRO_LOCKOUTS = "aits:macro:lockouts"


class RedisStore:
    """Async Redis client wrapper with non-blocking health verification and M01 cache."""

    def __init__(self, url: str, enabled: bool = True) -> None:
        self.url = url
        self.enabled = enabled
        self._client: aioredis.Redis | None = None
        self._offline_until: float = 0.0
        self._last_error: str | None = None

    def _is_circuit_open(self) -> bool:
        return time.monotonic() < self._offline_until

    def _trip_circuit(self, exc: Exception) -> None:
        self._offline_until = time.monotonic() + 30.0
        self._last_error = str(exc)

    async def connect(self) -> None:
        """Create the async Redis connection pool if enabled."""
        if not self.enabled:
            logger.info("Redis is disabled via configuration.")
            return
        self._client = aioredis.from_url(
            self.url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )

    async def close(self) -> None:
        """Close the Redis connection pool cleanly."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def client(self) -> aioredis.Redis | None:
        return self._client

    async def set_json(self, key: str, payload: Any, ttl_seconds: int = 3600) -> bool:
        """Serialize JSON payload to Redis with TTL; degrade gracefully if offline."""
        if not self.enabled or self._client is None or self._is_circuit_open():
            return False
        try:
            raw = json.dumps(payload, default=str)
            await self._client.set(key, raw, ex=ttl_seconds)
            self._offline_until = 0.0
            return True
        except Exception as exc:
            self._trip_circuit(exc)
            logger.debug("Redis set_json skipped for {}: {}", key, exc)
            return False

    async def get_json(self, key: str) -> Any | None:
        """Retrieve and deserialize JSON payload from Redis; return None if offline/miss."""
        if not self.enabled or self._client is None or self._is_circuit_open():
            return None
        try:
            raw = await self._client.get(key)
            self._offline_until = 0.0
            return json.loads(raw) if raw is not None else None
        except Exception as exc:
            self._trip_circuit(exc)
            logger.debug("Redis get_json skipped for {}: {}", key, exc)
            return None

    async def publish_event(self, channel: str, payload: Any) -> bool:
        """Publish a JSON event to a Redis Pub/Sub channel."""
        if not self.enabled or self._client is None or self._is_circuit_open():
            return False
        try:
            raw = json.dumps(payload, default=str)
            await self._client.publish(channel, raw)
            self._offline_until = 0.0
            return True
        except Exception as exc:
            self._trip_circuit(exc)
            logger.debug("Redis publish_event skipped on {}: {}", channel, exc)
            return False

    async def health_check(self) -> dict[str, Any]:
        """Check Redis availability without blocking if the service is offline."""
        if not self.enabled:
            return {
                "status": "disabled",
                "configured": False,
                "url": self.url,
            }

        if self._client is None:
            await self.connect()

        if self._client is None:
            return {
                "status": "unavailable",
                "configured": True,
                "url": self.url,
                "error": "Redis client not initialized",
            }

        if self._is_circuit_open():
            return {
                "status": "unavailable",
                "configured": True,
                "url": self.url,
                "error": self._last_error or "Redis offline (circuit open)",
                "note": (
                    "Redis is optional during initial development; "
                    "start local Redis or Docker Compose to enable."
                ),
            }

        start = time.perf_counter()
        try:
            pong = await self._client.ping()
            self._offline_until = 0.0
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return {
                "status": "connected" if pong else "unavailable",
                "configured": True,
                "url": self.url,
                "latency_ms": latency_ms,
            }
        except Exception as exc:
            self._trip_circuit(exc)
            return {
                "status": "unavailable",
                "configured": True,
                "url": self.url,
                "error": str(exc),
                "note": (
                    "Redis is optional during initial development; "
                    "start local Redis or Docker Compose to enable."
                ),
            }

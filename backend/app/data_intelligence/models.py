"""Pydantic models for the Multi-Source Market Data Intelligence Engine."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class SourceStatus(StrEnum):
    CONNECTED = "CONNECTED"
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    RATE_LIMITED = "RATE_LIMITED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    DISCONNECTED = "DISCONNECTED"
    INVALID_RESPONSE = "INVALID_RESPONSE"
    UNSUPPORTED = "UNSUPPORTED"
    DISABLED = "DISABLED"


class DataClassification(StrEnum):
    BROKER_MT5 = "BROKER_MT5"
    ACTUAL_EXCHANGE = "ACTUAL_EXCHANGE"
    MACRO_OFFICIAL = "MACRO_OFFICIAL"
    NEWS_PUBLIC = "NEWS_PUBLIC"
    AGGREGATED_DELAYED = "AGGREGATED_DELAYED"
    ESTIMATED = "ESTIMATED"


class DataSourceRecord(BaseModel):
    id: str
    name: str
    category: str  # FOREX | CRYPTO | MACRO | NEWS | BROKER
    api_url: str
    docs_url: str
    data_types: list[str]
    supported_instruments: list[str]
    supported_markets: list[str]
    is_realtime: bool
    historical_available: bool
    auth_required: bool
    api_key_status: str  # NONE_REQUIRED | CONFIGURED | MISSING
    rate_limit_desc: str
    free_plan_restrictions: str
    license_attribution: str
    classification: DataClassification
    priority: int = 10
    status: SourceStatus = SourceStatus.DISCONNECTED
    last_success_utc: datetime | None = None
    last_failure_utc: datetime | None = None
    last_error: str | None = None
    freshness_sec: float | None = None
    reliability_score: float = 0.0
    total_requests: int = 0
    failed_requests: int = 0
    avg_latency_ms: float = 0.0
    quota_used_today: int = 0
    quota_daily_limit: int | None = None
    rate_limit_remaining: int | None = None
    rate_limit_limit: int | None = None
    used_weight_1m: int | None = None
    discovered_symbols_count: int = 0
    websocket_status: str = "NOT_CONFIGURED"
    last_data_timestamp_utc: datetime | None = None


class NormalizedMarketRecord(BaseModel):
    provider_id: str
    provider_name: str
    original_symbol: str
    normalized_symbol: str
    event_timestamp_utc: datetime
    received_timestamp_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))
    data_type: str  # QUOTE | CANDLE | ORDERBOOK | FUNDING | MACRO | NEWS
    classification: DataClassification
    realtime_status: str  # REALTIME | DELAYED | DAILY | HISTORICAL
    quality_score: float
    quality_status: str  # VALID | STALE | DIVERGENT | INVALID
    payload: dict[str, Any]


class FallbackEvent(BaseModel):
    id: str
    timestamp_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))
    market: str
    symbol: str
    data_type: str
    failed_provider_id: str
    failure_type: str  # TEMPORARY | RATE_LIMIT | PERMANENT | AUTH
    fallback_provider_id: str | None = None
    status: str  # SWITCHED | RESTORED | NO_COMPATIBLE_FALLBACK
    reason: str


class GitHubRepoCandidate(BaseModel):
    full_name: str
    url: str
    category: str
    stars: int
    language: str | None = None
    license: str | None = None
    pushed_at: str | None = None
    archived: bool = False
    python_313_compatible: bool = True
    requires_paid_api: bool = False
    duplicates_existing: bool = False
    security_review: str
    recommendation: str  # INTEGRATED | REVIEW_QUEUE | SKIPPED


class DiscoveryReviewItem(BaseModel):
    id: str
    name: str
    kind: str  # API | GITHUB_REPO | DATASET | PACKAGE
    url: str
    why_useful: str
    license: str
    cost: str
    limitations: str
    dependencies: list[str]
    security_review: str
    compatibility: str
    recommendation: str  # APPROVE_FREE | NEEDS_API_KEY | NEEDS_USER_APPROVAL | REJECT
    status: str = "PENDING"  # PENDING | APPROVED | REJECTED | INTEGRATED
    discovered_at_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ProviderAuditEntry(BaseModel):
    timestamp_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))
    provider_id: str
    endpoint: str
    status_code: int | None = None
    latency_ms: float = 0.0
    success: bool
    error: str | None = None

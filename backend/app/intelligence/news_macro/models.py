"""Typed Pydantic v2 Data Contracts for M09 Global News & M10 Economic Calendar."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class CredibilityTier(StrEnum):
    OFFICIAL = "OFFICIAL"
    HIGH_CREDIBILITY = "HIGH_CREDIBILITY"
    CREDIBLE = "CREDIBLE"
    UNVERIFIED = "UNVERIFIED"
    RUMOUR = "RUMOUR"
    OPINION = "OPINION"
    UNKNOWN = "UNKNOWN"


class VerificationStatus(StrEnum):
    OFFICIAL_ANNOUNCEMENT = "OFFICIAL_ANNOUNCEMENT"
    MULTI_SOURCE_REPORTED = "MULTI_SOURCE_REPORTED"
    SINGLE_SOURCE_REPORTED = "SINGLE_SOURCE_REPORTED"
    UNVERIFIED_CLAIM = "UNVERIFIED_CLAIM"
    RUMOUR = "RUMOUR"
    OPINION = "OPINION"
    UNKNOWN = "UNKNOWN"


class SentimentLabel(StrEnum):
    POSITIVE = "POSITIVE"
    NEGATIVE = "NEGATIVE"
    NEUTRAL = "NEUTRAL"


class MarketImpactLevel(StrEnum):
    VERY_HIGH_IMPACT = "VERY_HIGH_IMPACT"
    HIGH_IMPACT = "HIGH_IMPACT"
    MEDIUM_IMPACT = "MEDIUM_IMPACT"
    LOW_IMPACT = "LOW_IMPACT"
    UNKNOWN_IMPACT = "UNKNOWN_IMPACT"


class EventImpactLevel(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class EventStatus(StrEnum):
    SCHEDULED = "SCHEDULED"
    UPCOMING = "UPCOMING"
    RELEASED = "RELEASED"
    DELAYED = "DELAYED"
    CANCELLED = "CANCELLED"
    RESCHEDULED = "RESCHEDULED"


class NewsSourceConfig(BaseModel):
    source_id: str
    name: str
    url: str
    category: str  # CENTRAL_BANK | CRYPTO | FOREX_MACRO | GENERAL_FINANCE
    source_type: str  # RSS | API_PUBLIC | API_KEY
    requires_api_key: bool = False
    is_official: bool = False
    base_credibility_score: float = Field(default=60.0, ge=0.0, le=100.0)
    enabled: bool = True
    fetch_interval_sec: int = 300


class SourceHealth(BaseModel):
    source_id: str
    name: str
    source_type: str
    status: str  # HEALTHY | API_KEY_MISSING | RATE_LIMITED | ERROR | DISABLED
    enabled: bool = True
    last_success_utc: datetime | None = None
    last_failure_utc: datetime | None = None
    last_error: str | None = None
    articles_fetched: int = 0


class ExtractedEntity(BaseModel):
    text: str
    entity_type: str  # CENTRAL_BANK | MACRO_TERM | CRYPTO | CURRENCY | REGULATOR | INSTITUTION
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    evidence: str = ""


class SymbolMapping(BaseModel):
    entity: str
    broker_symbol: str
    internal_symbol: str
    market_category: str
    relationship_type: str  # DIRECT | INDIRECT | RELATED | UNCERTAIN
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    reason: str = ""
    currencies_or_tokens: list[str] = Field(default_factory=list)


class SentimentResult(BaseModel):
    positive_prob: float = 0.0
    negative_prob: float = 0.0
    neutral_prob: float = 1.0
    dominant_sentiment: SentimentLabel = SentimentLabel.NEUTRAL
    confidence: float = 0.0
    model_version: str = "ProsusAI/finbert"
    inference_mode: str = "FINBERT_LOCAL"  # FINBERT_LOCAL | LEXICON_FALLBACK | UNAVAILABLE
    analyzed_at_utc: datetime


class BilingualSummary(BaseModel):
    summary_en: str
    summary_hi: str
    machine_generated: bool = True
    method: str = "STRUCTURED_EXTRACTIVE_BILINGUAL"


class NewsArticle(BaseModel):
    """Normalized, deduplicated, and analyzed financial news record (M09)."""

    article_id: str
    url_hash: str
    headline: str
    description: str = ""
    url: str
    source_name: str
    source_id: str
    author: str | None = None
    published_at_utc: datetime | None = None
    retrieved_at_utc: datetime
    original_language: str = "en"
    category: str = "GENERAL_FINANCE"
    extracted_text: str | None = None
    entities: list[ExtractedEntity] = Field(default_factory=list)
    affected_currencies: list[str] = Field(default_factory=list)
    symbols_mapped: list[str] = Field(default_factory=list)
    symbol_mappings: list[SymbolMapping] = Field(default_factory=list)
    credibility_tier: CredibilityTier = CredibilityTier.UNKNOWN
    credibility_score: float = Field(default=50.0, ge=0.0, le=100.0)
    credibility_reason: str = ""
    verification_status: VerificationStatus = VerificationStatus.UNKNOWN
    verification_evidence: str = ""
    duplicate_group_id: str | None = None
    related_sources: list[str] = Field(default_factory=list)
    similarity_score: float | None = None
    sentiment: SentimentResult | None = None
    summary: BilingualSummary | None = None
    market_impact: MarketImpactLevel = MarketImpactLevel.UNKNOWN_IMPACT
    directional_potential: str = (
        "DIRECTION_UNKNOWN"  # BULLISH | BEARISH | MIXED | DIRECTION_UNKNOWN
    )
    impact_reasoning: str = ""
    processing_status: str = "PROCESSED"


class EconomicEvent(BaseModel):
    """Normalized macroeconomic calendar event (M10)."""

    event_id: str
    event_name: str
    country: str
    currency: str
    category: str = "MACRO"
    scheduled_at_utc: datetime
    original_timezone: str = "UTC"
    impact_level: EventImpactLevel = EventImpactLevel.MEDIUM
    impact_reason: str = ""
    previous_value: str | None = None
    forecast_value: str | None = None
    actual_value: str | None = None
    revised_previous_value: str | None = None
    unit: str | None = None
    multiplier: str | None = None
    event_type: str | None = None  # event | indicator | holiday
    time_mode: str = "exact"  # exact | date_only | approximate
    source: str
    source_url: str = ""
    status: EventStatus = EventStatus.SCHEDULED
    countdown_seconds: int | None = None
    last_updated_utc: datetime


class MacroLockoutFlag(BaseModel):
    """Pre/Post-event trading restriction flag for future M18 Risk Engine."""

    lockout_id: str
    event_id: str
    event_name: str
    currency: str
    impact_level: EventImpactLevel
    affected_symbols: list[str] = Field(default_factory=list)
    restriction_start_utc: datetime
    restriction_end_utc: datetime
    active: bool = False
    approximate_time: bool = False
    reason: str
    created_at_utc: datetime
    expires_at_utc: datetime

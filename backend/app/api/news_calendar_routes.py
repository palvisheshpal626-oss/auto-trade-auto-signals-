"""M09 Global News Intelligence & M10 Economic Calendar REST API Endpoints."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.core.container import ServiceContainer, get_services
from app.intelligence.news_macro.models import (
    CredibilityTier,
    EventImpactLevel,
    MarketImpactLevel,
    SentimentLabel,
    VerificationStatus,
)

router = APIRouter()
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


class CalendarIngestRequest(BaseModel):
    events: list[dict[str, Any]]


class NewsSyncRequest(BaseModel):
    items: list[dict[str, Any]] | None = None


# --- M09 News Endpoints ---


@router.post("/api/v1/news/sync", tags=["News Intelligence"])
async def sync_news(
    services: ServicesDep, payload: NewsSyncRequest | None = None
) -> dict[str, Any]:
    """Trigger news ingestion & NLP processing (or ingest supplied test items)."""
    new_items = await services.news_macro.sync_news(raw_items=payload.items if payload else None)
    return {
        "new_articles": len(new_items),
        "total_articles": len(services.news_macro.articles),
        "last_sync_utc": (
            services.news_macro.last_sync_utc.isoformat()
            if services.news_macro.last_sync_utc
            else None
        ),
    }


@router.get("/api/v1/news", tags=["News Intelligence"])
async def list_news(
    services: ServicesDep,
    category: str | None = None,
    currency: str | None = None,
    symbol: str | None = None,
    sentiment: SentimentLabel | None = None,
    credibility: CredibilityTier | None = None,
    verification: VerificationStatus | None = None,
    impact: MarketImpactLevel | None = None,
    source: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """List normalized news articles with filtering and pagination."""
    items = list(reversed(services.news_macro.articles))
    if category:
        items = [a for a in items if a.category.upper() == category.upper()]
    if currency:
        ccy = currency.upper()
        items = [a for a in items if ccy in a.affected_currencies]
    if symbol:
        items = [a for a in items if symbol in a.symbols_mapped]
    if sentiment:
        items = [a for a in items if a.sentiment and a.sentiment.dominant_sentiment == sentiment]
    if credibility:
        items = [a for a in items if a.credibility_tier == credibility]
    if verification:
        items = [a for a in items if a.verification_status == verification]
    if impact:
        items = [a for a in items if a.market_impact == impact]
    if source:
        items = [a for a in items if source.lower() in a.source_name.lower()]

    total = len(items)
    page = items[offset : offset + limit]
    return {"total": total, "articles": [a.model_dump(mode="json") for a in page]}


@router.get("/api/v1/news/search", tags=["News Intelligence"])
async def search_news(
    q: str, services: ServicesDep, limit: int = Query(default=30, ge=1, le=100)
) -> dict[str, Any]:
    ql = q.strip().lower()
    matches = [
        a.model_dump(mode="json")
        for a in reversed(services.news_macro.articles)
        if ql in a.headline.lower() or ql in a.description.lower()
    ]
    return {"total": len(matches), "articles": matches[:limit]}


@router.get("/api/v1/news/sources", tags=["News Intelligence"])
async def list_news_sources(services: ServicesDep) -> dict[str, Any]:
    return {"sources": [s.model_dump(mode="json") for s in services.news_macro.fetcher.sources]}


@router.get("/api/v1/news/source-health", tags=["News Intelligence"])
async def news_source_health(services: ServicesDep) -> dict[str, Any]:
    return {
        "last_sync_utc": (
            services.news_macro.last_sync_utc.isoformat()
            if services.news_macro.last_sync_utc
            else None
        ),
        "sources": [h.model_dump(mode="json") for h in services.news_macro.fetcher.health.values()],
    }


@router.get("/api/v1/news/sentiment/{symbol}", tags=["News Intelligence"])
async def get_symbol_sentiment(symbol: str, services: ServicesDep) -> dict[str, Any]:
    matched = [a for a in services.news_macro.articles if symbol in a.symbols_mapped]
    return {
        "symbol": symbol,
        "articles_count": len(matched),
        "sentiments": [
            {
                "article_id": a.article_id,
                "headline": a.headline,
                "sentiment": a.sentiment.model_dump(mode="json") if a.sentiment else None,
            }
            for a in matched[-20:]
        ],
    }


@router.get("/api/v1/news/impact/{symbol}", tags=["News Intelligence"])
async def get_symbol_impact(symbol: str, services: ServicesDep) -> dict[str, Any]:
    matched = [a for a in services.news_macro.articles if symbol in a.symbols_mapped]
    return {
        "symbol": symbol,
        "articles_count": len(matched),
        "impacts": [
            {
                "article_id": a.article_id,
                "headline": a.headline,
                "market_impact": a.market_impact.value,
                "reasoning": a.impact_reasoning,
            }
            for a in matched[-20:]
        ],
    }


@router.get("/api/v1/news/entities/{symbol}", tags=["News Intelligence"])
async def get_symbol_entities(symbol: str, services: ServicesDep) -> dict[str, Any]:
    matched = [a for a in services.news_macro.articles if symbol in a.symbols_mapped]
    return {
        "symbol": symbol,
        "entities": [
            {
                "article_id": a.article_id,
                "entities": [e.model_dump(mode="json") for e in a.entities],
            }
            for a in matched[-20:]
        ],
    }


@router.get("/api/v1/news/{article_id}", tags=["News Intelligence"])
async def get_article_detail(article_id: str, services: ServicesDep) -> dict[str, Any]:
    for a in services.news_macro.articles:
        if a.article_id == article_id:
            return {"article": a.model_dump(mode="json")}
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found.")


@router.get("/api/v1/news/verification/{article_id}", tags=["News Intelligence"])
async def get_article_verification(article_id: str, services: ServicesDep) -> dict[str, Any]:
    for a in services.news_macro.articles:
        if a.article_id == article_id:
            return {
                "article_id": a.article_id,
                "credibility_tier": a.credibility_tier.value,
                "credibility_score": a.credibility_score,
                "verification_status": a.verification_status.value,
                "evidence": a.verification_evidence,
                "related_sources": a.related_sources,
            }
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found.")


@router.get("/api/v1/news/summary/{article_id}", tags=["News Intelligence"])
async def get_article_summary(article_id: str, services: ServicesDep) -> dict[str, Any]:
    for a in services.news_macro.articles:
        if a.article_id == article_id:
            return {
                "article_id": a.article_id,
                "summary": a.summary.model_dump(mode="json") if a.summary else None,
            }
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found.")


# --- M10 Economic Calendar Endpoints ---


@router.post("/api/v1/calendar/events/ingest", tags=["Economic Calendar"])
async def ingest_calendar_events(
    payload: CalendarIngestRequest, services: ServicesDep
) -> dict[str, Any]:
    ingested = services.news_macro.ingest_calendar_events(payload.events)
    await services.news_macro.refresh_lockouts_cache()
    return {"ingested_count": len(ingested), "events": ingested}


@router.post("/api/v1/calendar/sync", tags=["Economic Calendar"])
async def sync_live_calendar(
    services: ServicesDep,
    from_date: str | None = Query(default=None, alias="from"),
    to_date: str | None = Query(default=None, alias="to"),
    countries: str | None = None,
    importance: str | None = None,
) -> dict[str, Any]:
    """Fetch live economic calendar events from keyless biquote.io (57 countries) and persist."""
    synced = await services.news_macro.sync_calendar(
        from_iso=from_date,
        to_iso=to_date,
        countries=countries,
        importance=importance,
    )
    return {
        "synced_count": len(synced),
        "total_events": len(services.news_macro.calendar.events),
        "countries_count": len(services.news_macro.calendar.countries),
        "source_health": services.news_macro.calendar.source_health.get("biquote_calendar"),
    }


@router.get("/api/v1/calendar/countries", tags=["Economic Calendar"])
async def list_calendar_countries(services: ServicesDep) -> dict[str, Any]:
    """List supported economic calendar countries and currencies."""
    countries = services.news_macro.calendar.countries
    return {"count": len(countries), "countries": countries}


@router.get("/api/v1/calendar/events", tags=["Economic Calendar"])
async def list_calendar_events(
    services: ServicesDep,
    currency: str | None = None,
    impact: EventImpactLevel | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
) -> dict[str, Any]:
    events = services.news_macro.calendar.list_events(
        currency=currency, impact=impact, start_utc=start_date, end_utc=end_date
    )
    return {"count": len(events), "events": [e.model_dump(mode="json") for e in events]}


@router.get("/api/v1/calendar/upcoming", tags=["Economic Calendar"])
async def upcoming_calendar_events(
    services: ServicesDep, hours: int = Query(default=24, ge=1, le=720)
) -> dict[str, Any]:
    now = datetime.now(UTC)
    events = services.news_macro.calendar.list_events(
        start_utc=now, end_utc=now + timedelta(hours=hours), now_utc=now
    )
    return {"count": len(events), "events": [e.model_dump(mode="json") for e in events]}


@router.get("/api/v1/calendar/today", tags=["Economic Calendar"])
async def today_calendar_events(services: ServicesDep) -> dict[str, Any]:
    now = datetime.now(UTC)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    events = services.news_macro.calendar.list_events(start_utc=start, end_utc=end, now_utc=now)
    return {"count": len(events), "events": [e.model_dump(mode="json") for e in events]}


@router.get("/api/v1/calendar/week", tags=["Economic Calendar"])
async def week_calendar_events(services: ServicesDep) -> dict[str, Any]:
    now = datetime.now(UTC)
    events = services.news_macro.calendar.list_events(
        start_utc=now, end_utc=now + timedelta(days=7), now_utc=now
    )
    return {"count": len(events), "events": [e.model_dump(mode="json") for e in events]}


@router.get("/api/v1/calendar/month", tags=["Economic Calendar"])
async def month_calendar_events(services: ServicesDep) -> dict[str, Any]:
    now = datetime.now(UTC)
    events = services.news_macro.calendar.list_events(
        start_utc=now, end_utc=now + timedelta(days=30), now_utc=now
    )
    return {"count": len(events), "events": [e.model_dump(mode="json") for e in events]}


@router.get("/api/v1/calendar/countdown", tags=["Economic Calendar"])
async def calendar_countdown(services: ServicesDep) -> dict[str, Any]:
    now = datetime.now(UTC)
    events = services.news_macro.calendar.list_events(start_utc=now, now_utc=now)
    return {
        "next_event": events[0].model_dump(mode="json") if events else None,
        "upcoming": [e.model_dump(mode="json") for e in events[:10]],
    }


@router.get("/api/v1/calendar/restrictions", tags=["Economic Calendar"])
async def list_restrictions(services: ServicesDep) -> dict[str, Any]:
    flags = await services.news_macro.refresh_lockouts_cache()
    return {"count": len(flags), "restrictions": flags}


@router.get("/api/v1/calendar/restrictions/{symbol}", tags=["Economic Calendar"])
async def symbol_restrictions(symbol: str, services: ServicesDep) -> dict[str, Any]:
    flags = [
        f.model_dump(mode="json")
        for f in services.news_macro.calendar.compute_lockout_flags(symbol=symbol)
    ]
    return {"symbol": symbol, "count": len(flags), "restrictions": flags}


@router.get("/api/v1/calendar/source-health", tags=["Economic Calendar"])
async def calendar_source_health(services: ServicesDep) -> dict[str, Any]:
    return {"sources": services.news_macro.calendar.source_health}


@router.get("/api/v1/calendar/events/{event_id}", tags=["Economic Calendar"])
async def get_calendar_event(event_id: str, services: ServicesDep) -> dict[str, Any]:
    ev = services.news_macro.calendar.events.get(event_id)
    if ev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.")
    return {"event": ev.model_dump(mode="json")}

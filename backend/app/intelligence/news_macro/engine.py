"""M09 Global News Intelligence & M10 Economic Calendar Engine Coordinator."""

from datetime import UTC, datetime
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from loguru import logger

from app.intelligence.news_macro.calendar_engine import EconomicCalendarEngine
from app.intelligence.news_macro.fetcher import MultiSourceNewsFetcher
from app.intelligence.news_macro.models import NewsArticle
from app.intelligence.news_macro.nlp_pipeline import NewsNLPPipeline
from app.market_data.engine import MarketDataEngine
from app.persistence.redis_store import (
    KEY_MACRO_EVENTS,
    KEY_MACRO_LOCKOUTS,
    KEY_NEWS_HEALTH,
    KEY_NEWS_LATEST,
    RedisStore,
)
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore


class NewsMacroEngine:
    """Orchestrates M09 News Intelligence & M10 Economic Calendar with APScheduler."""

    def __init__(
        self,
        market_data: MarketDataEngine,
        redis: RedisStore,
        sqlite: SQLiteStore,
        supabase: SupabaseStore,
        finnhub_api_key: str = "",
        newsapi_key: str = "",
        fred_api_key: str = "",
        enable_scheduler: bool = True,
    ) -> None:
        self.market_data = market_data
        self.redis = redis
        self.sqlite = sqlite
        self.supabase = supabase
        self.fetcher = MultiSourceNewsFetcher(
            finnhub_api_key=finnhub_api_key,
            newsapi_key=newsapi_key,
        )
        source_map = {s.source_id: s for s in self.fetcher.sources}
        self.nlp = NewsNLPPipeline(market_data.symbols, source_map)
        self.calendar = EconomicCalendarEngine(
            symbol_discovery=market_data.symbols,
            fred_api_key=fred_api_key,
        )
        self.articles: list[NewsArticle] = []
        self._enable_scheduler = enable_scheduler
        self._scheduler: AsyncIOScheduler | None = None
        self.last_sync_utc: datetime | None = None

    async def start(self) -> None:
        """Load cached articles/events from SQLite and start APScheduler poller."""
        for raw_art in self.sqlite.load_news_articles(limit=200):
            try:
                self.articles.append(NewsArticle.model_validate(raw_art))
            except Exception:
                pass

        for raw_ev in self.sqlite.load_economic_events(limit=500):
            self.calendar.ingest_events([raw_ev])

        if self._enable_scheduler and self._scheduler is None:
            self._scheduler = AsyncIOScheduler(timezone="UTC")
            self._scheduler.add_job(
                self.sync_news,
                "interval",
                minutes=5,
                id="m09_news_sync",
                replace_existing=True,
            )
            self._scheduler.add_job(
                self.sync_calendar,
                "interval",
                minutes=30,
                id="m10_calendar_sync",
                replace_existing=True,
            )
            self._scheduler.start()
            import asyncio as _asyncio
            _asyncio.create_task(self.sync_calendar(), name="m10_calendar_initial_sync")
        logger.info(
            "M09+M10 NewsMacroEngine started (loaded {} articles, {} events).",
            len(self.articles),
            len(self.calendar.events),
        )

    async def shutdown(self) -> None:
        if self._scheduler is not None:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None
        logger.info("M09+M10 NewsMacroEngine shut down.")

    async def sync_news(self, raw_items: list[dict[str, Any]] | None = None) -> list[NewsArticle]:
        """Fetch (or accept injected test items), process NLP, and persist/cache."""
        items = raw_items if raw_items is not None else await self.fetcher.fetch_all()
        before_count = len(self.articles)
        self.articles = self.nlp.process_batch(items, existing_articles=self.articles)
        new_articles = self.articles[before_count:]

        for art in new_articles:
            dumped = art.model_dump(mode="json")
            self.sqlite.upsert_news_article(dumped)
            self._sync_article_supabase(art)

        self.last_sync_utc = datetime.now(UTC)
        await self.redis.set_json(
            KEY_NEWS_LATEST,
            [a.model_dump(mode="json") for a in self.articles[-100:]],
            ttl_seconds=300,
        )
        await self.redis.set_json(
            KEY_NEWS_HEALTH,
            {k: v.model_dump(mode="json") for k, v in self.fetcher.health.items()},
            ttl_seconds=300,
        )
        return new_articles

    def ingest_calendar_events(self, raw_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Ingest and persist economic events and refresh Redis lockout flags."""
        ingested = self.calendar.ingest_events(raw_events)
        for ev in ingested:
            self.sqlite.upsert_economic_event(ev.model_dump(mode="json"))
        return [ev.model_dump(mode="json") for ev in ingested]

    async def sync_calendar(
        self,
        *,
        from_iso: str | None = None,
        to_iso: str | None = None,
        countries: str | None = None,
        importance: str | None = None,
    ) -> list[dict[str, Any]]:
        """Sync live economic calendar from keyless biquote.io API and persist to SQLite."""
        ingested = await self.calendar.sync_from_biquote(
            from_iso=from_iso,
            to_iso=to_iso,
            countries=countries,
            importance=importance,
        )
        for ev in ingested:
            self.sqlite.upsert_economic_event(ev.model_dump(mode="json"))
        await self.refresh_lockouts_cache()
        return [ev.model_dump(mode="json") for ev in ingested]

    async def refresh_lockouts_cache(self) -> list[dict[str, Any]]:
        flags = [f.model_dump(mode="json") for f in self.calendar.compute_lockout_flags()]
        await self.redis.set_json(KEY_MACRO_LOCKOUTS, flags, ttl_seconds=120)
        await self.redis.set_json(
            KEY_MACRO_EVENTS,
            [e.model_dump(mode="json") for e in self.calendar.list_events()],
            ttl_seconds=300,
        )
        return flags

    def _sync_article_supabase(self, art: NewsArticle) -> None:
        if self.supabase.database_client is None:
            return
        try:
            self.supabase.database_client.table("news_articles").upsert(
                {
                    "article_id": art.article_id,
                    "url_hash": art.url_hash,
                    "source": art.source_name,
                    "credibility": art.credibility_score,
                    "symbols_mapped": art.symbols_mapped,
                    "sentiment": art.sentiment.dominant_sentiment.value
                    if art.sentiment
                    else "NEUTRAL",
                    "importance_score": art.market_impact.value,
                    "summary_en": art.summary.summary_en if art.summary else "",
                    "summary_hi": art.summary.summary_hi if art.summary else "",
                    "published_at": art.published_at_utc.isoformat()
                    if art.published_at_utc
                    else None,
                },
                on_conflict="url_hash",
            ).execute()
        except Exception as exc:
            logger.debug("Supabase news_articles sync skipped/queued locally: {}", exc)

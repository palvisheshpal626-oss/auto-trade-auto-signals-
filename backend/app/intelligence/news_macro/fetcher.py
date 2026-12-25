"""Multi-Source Global Financial News Fetcher & Source Health Tracker (M09)."""

import asyncio
import hashlib
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import dateparser
import feedparser
import httpx
from bs4 import BeautifulSoup
from loguru import logger

from app.intelligence.news_macro.models import NewsSourceConfig, SourceHealth

DEFAULT_NEWS_SOURCES: list[NewsSourceConfig] = [
    NewsSourceConfig(
        source_id="fed_rss",
        name="Federal Reserve Press Releases",
        url="https://www.federalreserve.gov/feeds/press_all.xml",
        category="CENTRAL_BANK",
        source_type="RSS",
        is_official=True,
        base_credibility_score=98.0,
    ),
    NewsSourceConfig(
        source_id="ecb_rss",
        name="European Central Bank Press",
        url="https://www.ecb.europa.eu/rss/press.html",
        category="CENTRAL_BANK",
        source_type="RSS",
        is_official=True,
        base_credibility_score=98.0,
    ),
    NewsSourceConfig(
        source_id="boe_rss",
        name="Bank of England News",
        url="https://www.bankofengland.co.uk/rss/news",
        category="CENTRAL_BANK",
        source_type="RSS",
        is_official=True,
        base_credibility_score=98.0,
    ),
    NewsSourceConfig(
        source_id="boj_rss",
        name="Bank of Japan What's New",
        url="https://www.boj.or.jp/en/rss/whatsnew.xml",
        category="CENTRAL_BANK",
        source_type="RSS",
        is_official=True,
        base_credibility_score=98.0,
    ),
    NewsSourceConfig(
        source_id="rbi_rss",
        name="Reserve Bank of India Press Releases",
        url="https://www.rbi.org.in/pressreleases_rss.xml",
        category="CENTRAL_BANK",
        source_type="RSS",
        is_official=True,
        base_credibility_score=98.0,
    ),
    NewsSourceConfig(
        source_id="coindesk_rss",
        name="CoinDesk",
        url="https://www.coindesk.com/arc/outboundfeeds/rss/",
        category="CRYPTO",
        source_type="RSS",
        is_official=False,
        base_credibility_score=78.0,
    ),
    NewsSourceConfig(
        source_id="cointelegraph_rss",
        name="Cointelegraph",
        url="https://cointelegraph.com/rss",
        category="CRYPTO",
        source_type="RSS",
        is_official=False,
        base_credibility_score=72.0,
    ),
    NewsSourceConfig(
        source_id="gdelt_api",
        name="GDELT Project Doc 2.0",
        url="https://api.gdeltproject.org/api/v2/doc/doc",
        category="FOREX_MACRO",
        source_type="API_PUBLIC",
        is_official=False,
        base_credibility_score=65.0,
    ),
    NewsSourceConfig(
        source_id="finnhub_api",
        name="Finnhub Market News",
        url="https://finnhub.io/api/v1/news",
        category="FOREX_MACRO",
        source_type="API_KEY",
        requires_api_key=True,
        base_credibility_score=80.0,
    ),
    NewsSourceConfig(
        source_id="newsapi_org",
        name="NewsAPI.org",
        url="https://newsapi.org/v2/everything",
        category="GENERAL_FINANCE",
        source_type="API_KEY",
        requires_api_key=True,
        base_credibility_score=75.0,
    ),
]


def canonicalize_url(raw_url: str) -> str:
    """Strip tracking parameters (utm_*, fbclid, etc.) for reliable URL hashing."""
    parsed = urlparse(raw_url.strip())
    clean_qs = [
        (k, v)
        for k, v in parse_qsl(parsed.query)
        if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid", "ref"}
    ]
    return urlunparse(
        (
            parsed.scheme.lower() or "https",
            parsed.netloc.lower(),
            parsed.path.rstrip("/") or "/",
            "",
            urlencode(clean_qs),
            "",
        )
    )


def url_sha256(url: str) -> str:
    return hashlib.sha256(canonicalize_url(url).encode("utf-8")).hexdigest()


def parse_utc_datetime(raw_dt: str | int | float | None) -> datetime | None:
    """Parse external date strings or epoch seconds to UTC without fabricating missing dates."""
    if raw_dt is None or raw_dt == "":
        return None
    if isinstance(raw_dt, (int, float)):
        return datetime.fromtimestamp(float(raw_dt), tz=UTC) if raw_dt > 0 else None
    parsed = dateparser.parse(str(raw_dt), settings={"RETURN_AS_TIMEZONE_AWARE": True})
    if parsed is None:
        return None
    return parsed.astimezone(UTC)


def clean_html_text(raw_html: str) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    return " ".join(soup.get_text(" ").split())


class MultiSourceNewsFetcher:
    """Fetches financial news asynchronously across RSS, GDELT, Finnhub, and NewsAPI."""

    def __init__(
        self,
        finnhub_api_key: str = "",
        newsapi_key: str = "",
        sources: list[NewsSourceConfig] | None = None,
        timeout_sec: float = 8.0,
    ) -> None:
        self._finnhub_key = finnhub_api_key.strip()
        self._newsapi_key = newsapi_key.strip()
        self.sources: list[NewsSourceConfig] = sources or list(DEFAULT_NEWS_SOURCES)
        self.timeout_sec = timeout_sec
        self.health: dict[str, SourceHealth] = {
            s.source_id: SourceHealth(
                source_id=s.source_id,
                name=s.name,
                source_type=s.source_type,
                status="API_KEY_MISSING"
                if (s.requires_api_key and not self._has_key(s.source_id))
                else "HEALTHY",
                enabled=s.enabled,
            )
            for s in self.sources
        }

    def _has_key(self, source_id: str) -> bool:
        if source_id == "finnhub_api":
            return bool(self._finnhub_key)
        if source_id == "newsapi_org":
            return bool(self._newsapi_key)
        return True

    async def fetch_all(self) -> list[dict[str, Any]]:
        """Fetch enabled sources concurrently; one failed source never blocks others."""
        tasks = [self._fetch_one(src) for src in self.sources if src.enabled]
        batches = await asyncio.gather(*tasks, return_exceptions=True)
        items: list[dict[str, Any]] = []
        for batch in batches:
            if isinstance(batch, list):
                items.extend(batch)
        return items

    async def _fetch_one(self, src: NewsSourceConfig) -> list[dict[str, Any]]:
        h = self.health[src.source_id]
        if src.requires_api_key and not self._has_key(src.source_id):
            h.status = "API_KEY_MISSING"
            h.last_error = f"Missing API key for {src.name} in backend .env."
            return []

        try:
            if src.source_type == "RSS":
                records = await self._fetch_rss(src)
            elif src.source_id == "gdelt_api":
                records = await self._fetch_gdelt(src)
            elif src.source_id == "finnhub_api":
                records = await self._fetch_finnhub(src)
            elif src.source_id == "newsapi_org":
                records = await self._fetch_newsapi(src)
            else:
                records = []

            h.status = "HEALTHY"
            h.last_success_utc = datetime.now(UTC)
            h.last_error = None
            h.articles_fetched += len(records)
            return records
        except httpx.HTTPStatusError as exc:
            h.last_failure_utc = datetime.now(UTC)
            h.status = "RATE_LIMITED" if exc.response.status_code == 429 else "ERROR"
            h.last_error = f"HTTP {exc.response.status_code}"
            logger.warning("News source {} failed: {}", src.source_id, h.last_error)
            return []
        except Exception as exc:
            h.last_failure_utc = datetime.now(UTC)
            h.status = "ERROR"
            h.last_error = str(exc)
            logger.warning("News source {} error: {}", src.source_id, exc)
            return []

    async def _get_with_backoff(
        self, url: str, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None
    ) -> httpx.Response:
        async with httpx.AsyncClient(timeout=self.timeout_sec, follow_redirects=True) as client:
            delay = 0.5
            for attempt in range(2):
                resp = await client.get(url, params=params, headers=headers)
                if resp.status_code == 429 and attempt == 0:
                    await asyncio.sleep(delay)
                    delay *= 2
                    continue
                resp.raise_for_status()
                return resp
            return resp  # pragma: no cover

    async def _fetch_rss(self, src: NewsSourceConfig) -> list[dict[str, Any]]:
        resp = await self._get_with_backoff(
            src.url, headers={"User-Agent": "AITS-Research-Terminal/0.1 (Localhost)"}
        )
        parsed = feedparser.parse(resp.text)
        out: list[dict[str, Any]] = []
        for entry in parsed.entries[:25]:
            link = str(entry.get("link", "") or "").strip()
            title = clean_html_text(str(entry.get("title", "") or ""))
            if not link or not title:
                continue
            desc = clean_html_text(str(entry.get("summary", entry.get("description", "")) or ""))
            pub_raw = entry.get("published") or entry.get("updated")
            out.append(
                {
                    "source_id": src.source_id,
                    "source_name": src.name,
                    "category": src.category,
                    "headline": title,
                    "description": desc,
                    "url": canonicalize_url(link),
                    "author": entry.get("author"),
                    "published_at_utc": parse_utc_datetime(pub_raw),
                }
            )
        return out

    async def _fetch_gdelt(self, src: NewsSourceConfig) -> list[dict[str, Any]]:
        resp = await self._get_with_backoff(
            src.url,
            params={
                "query": '(forex OR "central bank" OR inflation OR bitcoin OR ethereum)',
                "mode": "ArtList",
                "maxrecords": "20",
                "format": "json",
            },
        )
        data = resp.json()
        out: list[dict[str, Any]] = []
        for art in data.get("articles", [])[:20]:
            link = str(art.get("url", "") or "").strip()
            title = clean_html_text(str(art.get("title", "") or ""))
            if not link or not title:
                continue
            out.append(
                {
                    "source_id": src.source_id,
                    "source_name": art.get("domain") or src.name,
                    "category": src.category,
                    "headline": title,
                    "description": "",
                    "url": canonicalize_url(link),
                    "published_at_utc": parse_utc_datetime(art.get("seendate")),
                    "original_language": art.get("language", "en")[:2].lower(),
                }
            )
        return out

    async def _fetch_finnhub(self, src: NewsSourceConfig) -> list[dict[str, Any]]:
        resp = await self._get_with_backoff(
            src.url, params={"category": "forex", "token": self._finnhub_key}
        )
        out: list[dict[str, Any]] = []
        for art in resp.json()[:25]:
            link = str(art.get("url", "") or "").strip()
            title = clean_html_text(str(art.get("headline", "") or ""))
            if not link or not title:
                continue
            out.append(
                {
                    "source_id": src.source_id,
                    "source_name": art.get("source") or src.name,
                    "category": src.category,
                    "headline": title,
                    "description": clean_html_text(str(art.get("summary", "") or "")),
                    "url": canonicalize_url(link),
                    "published_at_utc": parse_utc_datetime(art.get("datetime")),
                }
            )
        return out

    async def _fetch_newsapi(self, src: NewsSourceConfig) -> list[dict[str, Any]]:
        resp = await self._get_with_backoff(
            src.url,
            params={
                "q": "forex OR inflation OR federal reserve OR bitcoin",
                "language": "en",
                "sortBy": "publishedAt",
                "pageSize": "20",
                "apiKey": self._newsapi_key,
            },
        )
        out: list[dict[str, Any]] = []
        for art in resp.json().get("articles", [])[:20]:
            link = str(art.get("url", "") or "").strip()
            title = clean_html_text(str(art.get("title", "") or ""))
            if not link or not title:
                continue
            out.append(
                {
                    "source_id": src.source_id,
                    "source_name": (art.get("source") or {}).get("name") or src.name,
                    "category": src.category,
                    "headline": title,
                    "description": clean_html_text(str(art.get("description", "") or "")),
                    "url": canonicalize_url(link),
                    "author": art.get("author"),
                    "published_at_utc": parse_utc_datetime(art.get("publishedAt")),
                }
            )
        return out

"""Automated tests for Phase 7: M09 Global News Intelligence & M10 Economic Calendar."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.intelligence.news_macro.calendar_engine import EconomicCalendarEngine
from app.intelligence.news_macro.fetcher import canonicalize_url, url_sha256
from app.intelligence.news_macro.models import (
    CredibilityTier,
    EventImpactLevel,
    MarketImpactLevel,
    NewsSourceConfig,
    SentimentLabel,
    VerificationStatus,
)
from app.intelligence.news_macro.nlp_pipeline import (
    EntityExtractorAndMapper,
    FinBERTSentimentEngine,
    NewsNLPPipeline,
    generate_bilingual_summary,
)
from app.main import create_app
from app.market_data.models import InstrumentCategory, NormalizedSymbol
from app.market_data.mt5_service import MT5Service
from app.market_data.normalizer import MarketDataNormalizer
from app.market_data.symbol_discovery import SymbolDiscoveryService
from app.market_data.validator import MarketDataValidator
from app.persistence.sqlite_store import SQLiteStore


def _make_discovery_with_symbols() -> SymbolDiscoveryService:
    svc = SymbolDiscoveryService(
        mt5_service=MT5Service(terminal_path="", login="", password="", server="", timeout_ms=1000),
        normalizer=MarketDataNormalizer(),
        validator=MarketDataValidator(),
    )
    svc._catalog = {
        "EURUSD.a": NormalizedSymbol(
            broker_symbol="EURUSD.a",
            internal_symbol="EURUSD",
            category=InstrumentCategory.FOREX,
            currency_base="EUR",
            currency_profit="USD",
            digits=5,
            point=0.00001,
            contract_size=100000.0,
            volume_min=0.01,
            volume_max=100.0,
            volume_step=0.01,
            visible=True,
        ),
        "BTCUSDm": NormalizedSymbol(
            broker_symbol="BTCUSDm",
            internal_symbol="BTCUSD",
            category=InstrumentCategory.CRYPTO,
            currency_base="BTC",
            currency_profit="USD",
            digits=2,
            point=0.01,
            contract_size=1.0,
            volume_min=0.01,
            volume_max=10.0,
            volume_step=0.01,
            visible=True,
        ),
    }
    return svc


def test_url_canonicalization_and_hashing() -> None:
    u1 = "HTTPS://Example.com/news/fed-rate/?utm_source=x&utm_medium=social&id=42#top"
    u2 = "https://example.com/news/fed-rate/?id=42"
    assert canonicalize_url(u1) == "https://example.com/news/fed-rate?id=42"
    assert url_sha256(u1) == url_sha256(u2)


def test_nlp_pipeline_dedup_credibility_entities_sentiment_and_bilingual() -> None:
    discovery = _make_discovery_with_symbols()

    fed_src = NewsSourceConfig(
        source_id="fed_rss",
        name="Federal Reserve Press Releases",
        url="https://www.federalreserve.gov/feeds/press_all.xml",
        category="CENTRAL_BANK",
        source_type="RSS",
        is_official=True,
        base_credibility_score=98.0,
    )
    crypto_src = NewsSourceConfig(
        source_id="coindesk_rss",
        name="CoinDesk",
        url="https://www.coindesk.com/arc/outboundfeeds/rss/",
        category="CRYPTO",
        source_type="RSS",
        is_official=False,
        base_credibility_score=78.0,
    )
    rumour_src = NewsSourceConfig(
        source_id="gdelt_api",
        name="GDELT Project Doc 2.0",
        url="https://api.gdeltproject.org/api/v2/doc/doc",
        category="FOREX_MACRO",
        source_type="API_PUBLIC",
        is_official=False,
        base_credibility_score=65.0,
    )
    sources_by_id = {
        "fed_rss": fed_src,
        "coindesk_rss": crypto_src,
        "gdelt_api": rumour_src,
    }
    pipeline = NewsNLPPipeline(symbol_discovery=discovery, source_configs=sources_by_id)

    now = datetime.now(UTC)
    raw_items = [
        {
            "source_id": "fed_rss",
            "source_name": fed_src.name,
            "category": "CENTRAL_BANK",
            "headline": (
                "Federal Reserve FOMC raises interest rate amid strong CPI inflation growth"
            ),
            "description": (
                "The Federal Reserve announced an interest rate decision citing strong growth."
            ),
            "url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary2026a.htm",
            "published_at_utc": now,
            "retrieved_at_utc": now,
        },
        {
            "source_id": "coindesk_rss",
            "source_name": crypto_src.name,
            "category": "CRYPTO",
            "headline": (
                "Federal Reserve FOMC raises interest rate amid strong CPI inflation growth!"
            ),
            "description": (
                "Syndicated report on Federal Reserve rate decision and Bitcoin reaction."
            ),
            "url": "https://www.coindesk.com/markets/2026/fed-rate-btc/",
            "published_at_utc": now + timedelta(minutes=10),
            "retrieved_at_utc": now,
        },
        {
            "source_id": "gdelt_api",
            "source_name": rumour_src.name,
            "category": "CRYPTO",
            "headline": ("Rumour: Unconfirmed sources say Bitcoin ETF faces ban and crash risk"),
            "description": "Unconfirmed speculation about Bitcoin ETF slump and loss.",
            "url": "https://example.org/rumour-btc-delay",
            "published_at_utc": now + timedelta(minutes=20),
            "retrieved_at_utc": now,
        },
    ]

    articles = pipeline.process_batch(raw_items, existing_articles=[])
    assert len(articles) == 3

    a_fed, a_cd, a_rum = articles
    assert a_fed.credibility_tier == CredibilityTier.OFFICIAL
    assert a_fed.verification_status == VerificationStatus.OFFICIAL_ANNOUNCEMENT
    assert a_fed.market_impact in {
        MarketImpactLevel.VERY_HIGH_IMPACT,
        MarketImpactLevel.HIGH_IMPACT,
    }
    assert "USD" in a_fed.affected_currencies
    assert "EURUSD.a" in a_fed.symbols_mapped

    # Fuzzy Deduplication / Multi-source link
    assert a_cd.duplicate_group_id is not None
    assert "Federal Reserve Press Releases" in a_cd.related_sources

    # Rumour detection & Negative sentiment
    assert a_rum.credibility_tier == CredibilityTier.RUMOUR
    assert a_rum.verification_status == VerificationStatus.RUMOUR
    assert a_rum.sentiment is not None
    assert a_rum.sentiment.dominant_sentiment == SentimentLabel.NEGATIVE
    assert a_rum.sentiment.inference_mode in {"LEXICON_FALLBACK", "FINBERT_LOCAL"}
    assert "BTCUSDm" in a_rum.symbols_mapped

    # Bilingual EN + HI summary
    assert a_fed.summary is not None
    assert a_fed.summary.summary_en
    assert a_fed.summary.summary_hi
    assert "सेंटिमेंट" in a_fed.summary.summary_hi


def test_bilingual_summary_and_sentiment_fallback() -> None:
    engine = FinBERTSentimentEngine()
    res = engine.analyze(
        "Bitcoin surge and strong rally after institutional adoption", allow_model_load=False
    )
    assert res.dominant_sentiment == SentimentLabel.POSITIVE
    assert res.inference_mode == "LEXICON_FALLBACK"
    assert abs((res.positive_prob + res.negative_prob + res.neutral_prob) - 1.0) < 0.01

    summ = generate_bilingual_summary(
        headline="ECB holds interest rate steady",
        source_name="ECB Press",
        currencies=["EUR"],
        sentiment=res,
        verification=VerificationStatus.OFFICIAL_ANNOUNCEMENT,
    )
    assert "ECB" in summ.summary_en
    assert "मशीन सारांश" in summ.summary_hi


def test_entity_mapper_preserves_broker_suffixes() -> None:
    discovery = _make_discovery_with_symbols()
    mapper = EntityExtractorAndMapper(symbol_discovery=discovery)
    entities, currencies, mappings = mapper.extract_and_map(
        "Federal Reserve and Bitcoin rally push EURUSD and BTC higher"
    )
    assert any(e.text == "Federal Reserve" for e in entities)
    assert "USD" in currencies
    assert "BTC" in currencies
    matched_syms = [m.broker_symbol for m in mappings]
    assert "EURUSD.a" in matched_syms
    assert "BTCUSDm" in matched_syms


def test_calendar_utc_normalization_countdown_and_lockout_flags() -> None:
    discovery = _make_discovery_with_symbols()
    cal = EconomicCalendarEngine(symbol_discovery=discovery, pre_event_mins=30, post_event_mins=15)

    now = datetime.now(UTC)
    soon_local = (now + timedelta(minutes=10)).astimezone()
    future_far = now + timedelta(days=5)

    ingested = cal.ingest_events(
        [
            {
                "event_id": "EVT-NFP-1",
                "event_name": "US Non-Farm Payrolls (NFP)",
                "country": "US",
                "currency": "USD",
                "scheduled_at_utc": soon_local.isoformat(),
                "original_timezone": "LOCAL",
                "previous_value": "210K",
                "forecast_value": None,
                "actual_value": None,
                "source": "TEST_CAL",
            },
            {
                "event_id": "EVT-LOW-2",
                "event_name": "Minor Housing Index",
                "country": "EU",
                "currency": "EUR",
                "impact_level": "LOW",
                "scheduled_at_utc": future_far.isoformat(),
                "source": "TEST_CAL",
            },
        ]
    )
    assert len(ingested) == 2
    nfp = cal.events["EVT-NFP-1"]
    assert nfp.impact_level == EventImpactLevel.HIGH
    assert nfp.scheduled_at_utc.tzinfo == UTC
    assert nfp.forecast_value is None
    assert nfp.actual_value is None

    flags = cal.compute_lockout_flags(now_utc=now, symbol="EURUSD.a")
    assert len(flags) == 1
    assert flags[0].active is True
    assert flags[0].event_id == "EVT-NFP-1"
    assert "EURUSD.a" in flags[0].affected_symbols


def test_sqlite_news_and_calendar_persistence(tmp_path: Path) -> None:
    db_path = tmp_path / "m09_m10.db"
    store = SQLiteStore(db_path=db_path)
    store.initialize()

    discovery = _make_discovery_with_symbols()
    pipeline = NewsNLPPipeline(symbol_discovery=discovery, source_configs={})
    now = datetime.now(UTC)
    art = pipeline.process_batch(
        [
            {
                "source_id": "fed_rss",
                "source_name": "Federal Reserve Press Releases",
                "category": "CENTRAL_BANK",
                "headline": "Federal Reserve monetary policy statement",
                "description": "Official FOMC statement.",
                "url": "https://www.federalreserve.gov/test-persist.htm",
                "published_at_utc": now,
                "retrieved_at_utc": now,
            }
        ],
        existing_articles=[],
    )[0]

    dumped = art.model_dump(mode="json")
    store.upsert_news_article(dumped)
    store.upsert_news_article(dumped)
    loaded = store.load_news_articles(limit=10)
    assert len(loaded) == 1

    cal = EconomicCalendarEngine(symbol_discovery=discovery)
    ev = cal.ingest_events(
        [
            {
                "event_id": "EVT-CPI-1",
                "event_name": "US CPI YoY",
                "currency": "USD",
                "scheduled_at_utc": (now + timedelta(hours=2)).isoformat(),
            }
        ]
    )[0]
    store.upsert_economic_event(ev.model_dump(mode="json"))
    loaded_ev = store.load_economic_events(limit=10)
    assert len(loaded_ev) == 1


def test_news_and_calendar_api_endpoints(tmp_path: Path) -> None:
    cfg = Settings(
        SQLITE_PATH=str(tmp_path / "api_test.db"),
        DUCKDB_PATH=str(tmp_path / "api_test.duckdb"),
        PARQUET_DIR=str(tmp_path / "parquet"),
        LOG_DIR=str(tmp_path / "logs"),
        REDIS_ENABLED=False,
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        client.app.state.services.news_macro.nlp.mapper.discovery._catalog = (  # type: ignore[union-attr]
            _make_discovery_with_symbols()._catalog
        )

        now_iso = datetime.now(UTC).isoformat()
        sync_resp = client.post(
            "/api/v1/news/sync",
            json={
                "items": [
                    {
                        "source_id": "fed_rss",
                        "source_name": "Federal Reserve Press Releases",
                        "category": "CENTRAL_BANK",
                        "headline": (
                            "Federal Reserve FOMC keeps interest rate steady on inflation outlook"
                        ),
                        "description": "FOMC rate decision announcement.",
                        "url": "https://www.federalreserve.gov/api-test-1.htm",
                        "published_at_utc": now_iso,
                        "retrieved_at_utc": now_iso,
                    }
                ]
            },
        )
        assert sync_resp.status_code == 200
        assert sync_resp.json()["new_articles"] == 1

        list_resp = client.get("/api/v1/news?currency=USD")
        assert list_resp.status_code == 200
        articles = list_resp.json()["articles"]
        assert len(articles) == 1
        art_id = articles[0]["article_id"]

        assert client.get("/api/v1/news/search?q=FOMC").json()["total"] == 1
        assert client.get("/api/v1/news/sources").status_code == 200
        assert client.get("/api/v1/news/source-health").status_code == 200
        assert client.get(f"/api/v1/news/{art_id}").status_code == 200
        assert client.get(f"/api/v1/news/verification/{art_id}").status_code == 200
        assert client.get(f"/api/v1/news/summary/{art_id}").json()["summary"]["summary_hi"]
        assert client.get("/api/v1/news/sentiment/EURUSD.a").status_code == 200
        assert client.get("/api/v1/news/impact/EURUSD.a").status_code == 200
        assert client.get("/api/v1/news/entities/EURUSD.a").status_code == 200

        ev_time = (datetime.now(UTC) + timedelta(minutes=15)).isoformat()
        cal_ingest = client.post(
            "/api/v1/calendar/events/ingest",
            json={
                "events": [
                    {
                        "event_id": "EVT-API-1",
                        "event_name": "FOMC Rate Decision",
                        "country": "US",
                        "currency": "USD",
                        "scheduled_at_utc": ev_time,
                        "source": "TEST",
                    }
                ]
            },
        )
        assert cal_ingest.status_code == 200
        assert cal_ingest.json()["ingested_count"] == 1

        assert client.get("/api/v1/calendar/events").json()["count"] == 1
        assert client.get("/api/v1/calendar/upcoming?hours=24").json()["count"] == 1
        assert client.get("/api/v1/calendar/today").status_code == 200
        assert client.get("/api/v1/calendar/week").json()["count"] == 1
        assert client.get("/api/v1/calendar/month").json()["count"] == 1
        assert (
            client.get("/api/v1/calendar/countdown").json()["next_event"]["event_id"] == "EVT-API-1"
        )
        assert client.get("/api/v1/calendar/restrictions").json()["count"] == 1
        assert client.get("/api/v1/calendar/restrictions/EURUSD.a").json()["count"] == 1
        assert client.get("/api/v1/calendar/source-health").status_code == 200
        assert client.get("/api/v1/calendar/events/EVT-API-1").status_code == 200

# Phase 7 Progress Report — M09 Global News Intelligence & M10 Economic Calendar

## 1. Master Reference & Scope
- **Master Specification:** `AI Autonomous Trading System — Complete Tool Development Blueprint.pdf` (M09 Global News Intelligence, M10 Economic Calendar, Workflow B, `news_articles` & `economic_events` ERD, Section 12 & 13).
- **Phase Scope:** Phase 7 only — M09 Global News Intelligence Engine and M10 Economic Calendar Engine.
- **Boundary Preserved:** M11 (AI/ML 15 Specialist Agents), M12 (Strategy Library), M18 (Risk Engine), and M19 (MT5 Execution) were **not** implemented. No live trades, notifications, or auth systems were added.

## 2. Implemented Backend Modules (`backend/app/intelligence/news_macro/`)
1. **`models.py`**: Typed Pydantic v2 data contracts (`NewsSourceConfig`, `SourceHealth`, `ExtractedEntity`, `SymbolMapping`, `SentimentResult`, `BilingualSummary`, `NewsArticle`, `EconomicEvent`, `MacroLockoutFlag`, and enums `CredibilityTier`, `VerificationStatus`, `SentimentLabel`, `MarketImpactLevel`, `EventImpactLevel`, `EventStatus`).
2. **`fetcher.py`**: `MultiSourceNewsFetcher` supporting:
   - Official Central Bank RSS: Federal Reserve, ECB, Bank of England, Bank of Japan, Reserve Bank of India.
   - Crypto RSS: CoinDesk, Cointelegraph.
   - Public API: GDELT Doc 2.0.
   - Optional API-key sources: Finnhub (`FINNHUB_API_KEY`), NewsAPI (`NEWSAPI_KEY`) — cleanly flagged `API_KEY_MISSING` when unset.
   - URL canonicalization (`canonicalize_url`), SHA-256 hashing (`url_sha256`), `dateparser` UTC normalization, and per-source health tracking.
3. **`nlp_pipeline.py`**: `NewsNLPPipeline`, `EntityExtractorAndMapper`, `FinBERTSentimentEngine`, and `generate_bilingual_summary`:
   - RapidFuzz fuzzy deduplication (`fuzz.token_sort_ratio`, multi-source attribution preserved).
   - Credibility & Rumour/Verified classification (`OFFICIAL`, `HIGH_CREDIBILITY`, `CREDIBLE`, `UNVERIFIED`, `RUMOUR`, `OPINION`).
   - Entity extraction (central banks, macro terms, crypto assets/regulators/exchanges) & dynamic mapping to M01 broker symbols (preserving suffixes like `EURUSD.a`, `BTCUSDm`).
   - Financial sentiment (`ProsusAI/finbert` lazy-loaded when `torch` + model weights are available; explicitly tagged `LEXICON_FALLBACK` when offline/without `torch`).
   - Machine-generated English + Hindi (`summary_en`, `summary_hi`) summaries.
   - Market-impact classification (`VERY_HIGH_IMPACT`, `HIGH_IMPACT`, `MEDIUM_IMPACT`, `LOW_IMPACT`, `UNKNOWN_IMPACT`) kept separate from sentiment and credibility.
4. **`calendar_engine.py`**: `EconomicCalendarEngine`:
   - UTC timestamp normalization, rule-based + provider high-impact classification (NFP, CPI, FOMC, ECB, BoE, BoJ, RBI, GDP, PPI, PMI, Retail Sales).
   - Real-time countdowns (`countdown_seconds`).
   - Optional FRED API macro series fetcher (`FRED_API_KEY`).
   - `MacroLockoutFlag` pre/post-event restriction generator (default `-30m / +15m`) cached in Redis (`macro:lockouts:active`) for future M18 Risk Engine consumption.
5. **`engine.py`**: `NewsMacroEngine` coordinating APScheduler (`AsyncIOScheduler`), SQLite preload/upsert, Redis caching (`news:latest`, `news:source_health`, `macro:events:upcoming`, `macro:lockouts:active`), and optional Supabase `news_articles` upsert.

## 3. Persistence, Configuration & API Routes
- **`backend/app/config.py` & `.env.example`**: Backend-only `SecretStr` settings for `FINNHUB_API_KEY`, `NEWSAPI_KEY`, and `FRED_API_KEY`.
- **`backend/app/persistence/sqlite_store.py`**: Migration `0004_m09_m10_news_calendar` creating `m09_news_articles` and `m10_economic_events`.
- **`backend/app/api/news_calendar_routes.py`**: 22 REST endpoints under `/api/v1/news*` and `/api/v1/calendar*`.
- **`backend/app/core/container.py`, `backend/app/main.py`, `backend/app/api/routes.py`**: Wired `NewsMacroEngine` lifecycle, registered `news_calendar_router`, and updated `M09-M10` registry status to `phase7_active`.

## 4. Frontend Dashboard (`frontend/src/app/news/page.tsx`)
- Activated `News & Macro (M09-M10)` (`/news`) in `TerminalShell.tsx` and updated the header badge to `PHASE 7`.
- Implemented Global News Feed with search/currency/sentiment filters, News Details (entities, M01 symbol mappings, sentiment probabilities & mode, verification evidence, English + Hindi summaries), Economic Calendar (`today`/`week`/`month`/`all` + live countdown + restriction status), and Overview & Source Health.

## 5. Verification Results
- **Backend Lint:** `ruff check app tests` — `All checks passed!`
- **Backend Tests:** `pytest -v` — `48 passed, 3 warnings in 10.62s` (includes 7 new Phase 7 tests in `tests/test_m09_m10_news_macro.py` and updated migration count `4` in `tests/test_storage_foundation.py`).
- **NLP Batch Benchmark (100 articles):** `32.01 ms`, peak traced memory `0.980 MB`.
- **Frontend Build:** `npm run typecheck` (`tsc --noEmit`) and `npm run build` (`next build`) — exited `0`, `/news` compiled at `5.61 kB` (`117 kB` First Load JS).

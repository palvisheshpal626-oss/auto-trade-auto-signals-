"""M09 NLP Pipeline: Deduplication, Credibility, Entities, FinBERT, EN/HI Summary & Impact."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from rapidfuzz import fuzz

from app.intelligence.news_macro.fetcher import url_sha256
from app.intelligence.news_macro.models import (
    BilingualSummary,
    CredibilityTier,
    ExtractedEntity,
    MarketImpactLevel,
    NewsArticle,
    NewsSourceConfig,
    SentimentLabel,
    SentimentResult,
    SymbolMapping,
    VerificationStatus,
)
from app.market_data.symbol_discovery import SymbolDiscoveryService

CENTRAL_BANK_MAP: dict[str, tuple[str, str]] = {
    "federal reserve": ("USD", "Federal Reserve"),
    "fed": ("USD", "Federal Reserve"),
    "fomc": ("USD", "Federal Reserve"),
    "european central bank": ("EUR", "European Central Bank"),
    "ecb": ("EUR", "European Central Bank"),
    "bank of england": ("GBP", "Bank of England"),
    "boe": ("GBP", "Bank of England"),
    "bank of japan": ("JPY", "Bank of Japan"),
    "boj": ("JPY", "Bank of Japan"),
    "reserve bank of india": ("INR", "Reserve Bank of India"),
    "rbi": ("INR", "Reserve Bank of India"),
    "swiss national bank": ("CHF", "Swiss National Bank"),
    "snb": ("CHF", "Swiss National Bank"),
    "bank of canada": ("CAD", "Bank of Canada"),
    "boc": ("CAD", "Bank of Canada"),
    "reserve bank of australia": ("AUD", "Reserve Bank of Australia"),
    "rba": ("AUD", "Reserve Bank of Australia"),
    "reserve bank of new zealand": ("NZD", "Reserve Bank of New Zealand"),
    "rbnz": ("NZD", "Reserve Bank of New Zealand"),
}

MACRO_TERMS = [
    "cpi",
    "core cpi",
    "ppi",
    "nfp",
    "non-farm payroll",
    "unemployment",
    "gdp",
    "pmi",
    "retail sales",
    "interest rate",
    "rate decision",
    "inflation",
    "monetary policy",
]

CRYPTO_ENTITY_MAP: dict[str, str] = {
    "bitcoin": "BTC",
    "btc": "BTC",
    "ethereum": "ETH",
    "eth": "ETH",
    "solana": "SOL",
    "ripple": "XRP",
    "xrp": "XRP",
    "stablecoin": "USDT",
    "sec": "CRYPTO_REG",
    "binance": "CRYPTO_EXCHANGE",
    "coinbase": "CRYPTO_EXCHANGE",
}

RUMOUR_MARKERS = ("rumour", "rumor", "unconfirmed", "sources say", "allegedly", "speculation")
OPINION_MARKERS = ("opinion:", "editorial:", "commentary:", "why i think", "column:")

POS_WORDS = {
    "surge",
    "rally",
    "growth",
    "beat",
    "strong",
    "hawkish",
    "approval",
    "adoption",
    "expansion",
    "gain",
    "rise",
    "optimism",
}
NEG_WORDS = {
    "drop",
    "crash",
    "recession",
    "miss",
    "weak",
    "dovish",
    "hack",
    "ban",
    "lawsuit",
    "default",
    "slump",
    "inflationary",
    "decline",
    "fall",
}


class EntityExtractorAndMapper:
    """Extracts central banks, macro terms, and crypto entities and maps to M01 symbols."""

    def __init__(self, symbol_discovery: SymbolDiscoveryService) -> None:
        self.discovery = symbol_discovery

    def extract_and_map(
        self, headline: str, description: str = ""
    ) -> tuple[list[ExtractedEntity], list[str], list[SymbolMapping]]:
        blob = f" {headline} {description} ".lower()
        entities: list[ExtractedEntity] = []
        currencies: set[str] = set()
        tokens: set[str] = set()

        for kw, (ccy, label) in CENTRAL_BANK_MAP.items():
            if f" {kw} " in blob:
                entities.append(
                    ExtractedEntity(
                        text=label,
                        entity_type="CENTRAL_BANK",
                        confidence=0.9,
                        evidence=f"Matched '{kw}'",
                    )
                )
                currencies.add(ccy)

        for term in MACRO_TERMS:
            if term in blob:
                entities.append(
                    ExtractedEntity(
                        text=term.upper(),
                        entity_type="MACRO_TERM",
                        confidence=0.85,
                        evidence=f"Matched macro term '{term}'",
                    )
                )

        for kw, tok in CRYPTO_ENTITY_MAP.items():
            if f" {kw} " in blob:
                etype = (
                    "REGULATOR"
                    if tok == "CRYPTO_REG"
                    else ("EXCHANGE" if tok == "CRYPTO_EXCHANGE" else "CRYPTO")
                )
                entities.append(
                    ExtractedEntity(
                        text=kw.upper(),
                        entity_type=etype,
                        confidence=0.85,
                        evidence=f"Matched '{kw}'",
                    )
                )
                if etype == "CRYPTO":
                    tokens.add(tok)

        for ccy in ("USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "INR"):
            if f" {ccy.lower()} " in blob:
                currencies.add(ccy)

        mappings: list[SymbolMapping] = []
        all_syms = self.discovery.filter_symbols()
        for sym in all_syms:
            base = sym.currency_base.upper()
            prof = sym.currency_profit.upper()
            internal = sym.internal_symbol.upper()
            matched_ccys = [c for c in currencies if c in {base, prof} or c in internal]
            matched_toks = [t for t in tokens if t in {base} or internal.startswith(t)]

            if matched_ccys or matched_toks:
                rel = "DIRECT" if (len(matched_ccys) >= 1 or matched_toks) else "RELATED"
                mappings.append(
                    SymbolMapping(
                        entity=", ".join(matched_ccys + matched_toks),
                        broker_symbol=sym.broker_symbol,
                        internal_symbol=sym.internal_symbol,
                        market_category=sym.category.value,
                        relationship_type=rel,
                        confidence=0.85 if rel == "DIRECT" else 0.6,
                        reason=f"Matched {matched_ccys + matched_toks} against M01 symbol specs",
                        currencies_or_tokens=matched_ccys + matched_toks,
                    )
                )

        return entities, sorted(currencies | tokens), mappings


class FinBERTSentimentEngine:
    """Financial sentiment engine using ProsusAI/finbert with clean offline fallback."""

    def __init__(self) -> None:
        self._pipeline: Any = None
        self._attempted_load = False
        self._load_error: str | None = None

    def _try_load(self) -> None:
        if self._attempted_load:
            return
        self._attempted_load = True
        try:
            import torch  # noqa: F401
            from transformers import pipeline

            self._pipeline = pipeline(
                "sentiment-analysis",
                model="ProsusAI/finbert",
                tokenizer="ProsusAI/finbert",
                top_k=None,
            )
        except Exception as exc:
            self._load_error = str(exc)
            self._pipeline = None

    def analyze(self, text: str, allow_model_load: bool = False) -> SentimentResult:
        now = datetime.now(UTC)
        cleaned = (text or "").strip()
        if not cleaned:
            return SentimentResult(
                dominant_sentiment=SentimentLabel.NEUTRAL,
                confidence=0.0,
                inference_mode="UNAVAILABLE",
                analyzed_at_utc=now,
            )

        if allow_model_load:
            self._try_load()

        if self._pipeline is not None:
            try:
                scores = self._pipeline(cleaned[:512])[0]
                probs = {s["label"].lower(): float(s["score"]) for s in scores}
                pos = probs.get("positive", 0.0)
                neg = probs.get("negative", 0.0)
                neu = probs.get("neutral", 0.0)
                dom = max(
                    [
                        (SentimentLabel.POSITIVE, pos),
                        (SentimentLabel.NEGATIVE, neg),
                        (SentimentLabel.NEUTRAL, neu),
                    ],
                    key=lambda x: x[1],
                )
                return SentimentResult(
                    positive_prob=round(pos, 4),
                    negative_prob=round(neg, 4),
                    neutral_prob=round(neu, 4),
                    dominant_sentiment=dom[0],
                    confidence=round(dom[1], 4),
                    inference_mode="FINBERT_LOCAL",
                    analyzed_at_utc=now,
                )
            except Exception:
                pass

        # Deterministic financial lexicon fallback (explicitly labeled)
        words = set(cleaned.lower().replace(",", " ").replace(".", " ").split())
        pos_hits = len(words & POS_WORDS)
        neg_hits = len(words & NEG_WORDS)
        total = pos_hits + neg_hits
        if total == 0:
            return SentimentResult(
                positive_prob=0.1,
                negative_prob=0.1,
                neutral_prob=0.8,
                dominant_sentiment=SentimentLabel.NEUTRAL,
                confidence=0.8,
                inference_mode="LEXICON_FALLBACK",
                analyzed_at_utc=now,
            )
        pos_p = round(pos_hits / total * 0.85, 4)
        neg_p = round(neg_hits / total * 0.85, 4)
        neu_p = round(max(0.0, 1.0 - pos_p - neg_p), 4)
        dom = (
            SentimentLabel.POSITIVE
            if pos_hits > neg_hits
            else (SentimentLabel.NEGATIVE if neg_hits > pos_hits else SentimentLabel.NEUTRAL)
        )
        return SentimentResult(
            positive_prob=pos_p,
            negative_prob=neg_p,
            neutral_prob=neu_p,
            dominant_sentiment=dom,
            confidence=round(max(pos_p, neg_p, neu_p), 4),
            inference_mode="LEXICON_FALLBACK",
            analyzed_at_utc=now,
        )


def generate_bilingual_summary(
    headline: str,
    source_name: str,
    currencies: list[str],
    sentiment: SentimentResult,
    verification: VerificationStatus,
) -> BilingualSummary:
    """Generate factual English & Hindi summaries clearly labeled machine-generated."""
    ccy_str = ", ".join(currencies) if currencies else "broader financial markets"
    en = (
        f"[Machine Summary] {source_name} reported: '{headline}'. "
        f"Affected assets/currencies: {ccy_str}. "
        f"Sentiment: {sentiment.dominant_sentiment.value} ({sentiment.inference_mode}). "
        f"Verification: {verification.value}."
    )
    sent_hi = {
        SentimentLabel.POSITIVE: "सकारात्मक",
        SentimentLabel.NEGATIVE: "नकारात्मक",
        SentimentLabel.NEUTRAL: "तटस्थ",
    }[sentiment.dominant_sentiment]
    ccy_hi = ", ".join(currencies) if currencies else "वैश्विक वित्तीय बाज़ार"
    hi = (
        f"[मशीन सारांश] {source_name} की रिपोर्ट: '{headline}'। "
        f"प्रभावित मुद्राएं/एसेट्स: {ccy_hi}। "
        f"सेंटिमेंट: {sent_hi} ({sentiment.inference_mode})। "
        f"सत्यापन स्थिति: {verification.value}।"
    )
    return BilingualSummary(summary_en=en, summary_hi=hi)


class NewsNLPPipeline:
    """Orchestrates deduplication, credibility, entities, sentiment, summaries & impact."""

    def __init__(
        self,
        symbol_discovery: SymbolDiscoveryService,
        source_configs: dict[str, NewsSourceConfig],
    ) -> None:
        self.mapper = EntityExtractorAndMapper(symbol_discovery)
        self.sentiment_engine = FinBERTSentimentEngine()
        self.source_configs = source_configs

    def process_batch(
        self,
        raw_items: list[dict[str, Any]],
        existing_articles: list[NewsArticle] | None = None,
        fuzzy_threshold: float = 82.0,
    ) -> list[NewsArticle]:
        now = datetime.now(UTC)
        processed: list[NewsArticle] = list(existing_articles or [])
        seen_hashes = {a.url_hash for a in processed}

        for item in raw_items:
            url = str(item.get("url", "") or "").strip()
            headline = str(item.get("headline", "") or "").strip()
            if not url or not headline:
                continue

            u_hash = url_sha256(url)
            if u_hash in seen_hashes:
                continue
            seen_hashes.add(u_hash)

            desc = str(item.get("description", "") or "")
            src_id = str(item.get("source_id", "unknown"))
            src_name = str(item.get("source_name", "Unknown"))
            src_cfg = self.source_configs.get(src_id)

            # Fuzzy deduplication against existing articles
            dup_group_id: str | None = None
            sim_score: float | None = None
            related_sources: list[str] = []
            for ex in processed:
                score = float(fuzz.token_sort_ratio(headline.lower(), ex.headline.lower()))
                if score >= fuzzy_threshold:
                    dup_group_id = ex.duplicate_group_id or f"DUP-{ex.article_id}"
                    sim_score = round(score, 2)
                    if src_name not in ex.related_sources and src_name != ex.source_name:
                        ex.related_sources.append(src_name)
                    related_sources = [ex.source_name]
                    break

            entities, currencies, mappings = self.mapper.extract_and_map(headline, desc)
            sentiment = self.sentiment_engine.analyze(f"{headline}. {desc}")

            # Credibility & Rumour/Verified classification
            blob_low = f"{headline} {desc}".lower()
            is_official = bool(src_cfg and src_cfg.is_official)
            base_cred = src_cfg.base_credibility_score if src_cfg else 55.0

            if is_official:
                cred_tier = CredibilityTier.OFFICIAL
                verif = VerificationStatus.OFFICIAL_ANNOUNCEMENT
                cred_reason = f"Published by official institution ({src_name})."
            elif any(m in blob_low for m in RUMOUR_MARKERS):
                cred_tier = CredibilityTier.RUMOUR
                verif = VerificationStatus.RUMOUR
                base_cred = min(base_cred, 35.0)
                cred_reason = "Contains unverified/rumour indicators."
            elif any(m in blob_low for m in OPINION_MARKERS):
                cred_tier = CredibilityTier.OPINION
                verif = VerificationStatus.OPINION
                base_cred = min(base_cred, 50.0)
                cred_reason = "Editorial or opinion commentary."
            elif dup_group_id is not None and related_sources:
                cred_tier = (
                    CredibilityTier.HIGH_CREDIBILITY
                    if base_cred >= 75
                    else CredibilityTier.CREDIBLE
                )
                verif = VerificationStatus.MULTI_SOURCE_REPORTED
                cred_reason = "Reported across multiple sources (attribution preserved)."
            else:
                cred_tier = (
                    CredibilityTier.CREDIBLE if base_cred >= 70 else CredibilityTier.UNVERIFIED
                )
                verif = VerificationStatus.SINGLE_SOURCE_REPORTED
                cred_reason = f"Single source ({src_name}) with base score {base_cred:.0f}."

            # Market Impact (separate from sentiment & credibility)
            has_macro = any(e.entity_type in {"CENTRAL_BANK", "MACRO_TERM"} for e in entities)
            if is_official and has_macro:
                impact = MarketImpactLevel.VERY_HIGH_IMPACT
            elif has_macro or len(mappings) >= 2:
                impact = MarketImpactLevel.HIGH_IMPACT
            elif entities:
                impact = MarketImpactLevel.MEDIUM_IMPACT
            else:
                impact = MarketImpactLevel.LOW_IMPACT

            summary = generate_bilingual_summary(headline, src_name, currencies, sentiment, verif)

            processed.append(
                NewsArticle(
                    article_id=f"ART-{u_hash[:12]}",
                    url_hash=u_hash,
                    headline=headline,
                    description=desc,
                    url=url,
                    source_name=src_name,
                    source_id=src_id,
                    author=item.get("author"),
                    published_at_utc=item.get("published_at_utc"),
                    retrieved_at_utc=now,
                    original_language=str(item.get("original_language", "en")),
                    category=str(item.get("category", "GENERAL_FINANCE")),
                    entities=entities,
                    affected_currencies=currencies,
                    symbols_mapped=[m.broker_symbol for m in mappings],
                    symbol_mappings=mappings,
                    credibility_tier=cred_tier,
                    credibility_score=base_cred,
                    credibility_reason=cred_reason,
                    verification_status=verif,
                    verification_evidence=cred_reason,
                    duplicate_group_id=dup_group_id or f"DUP-{uuid4().hex[:8]}",
                    related_sources=related_sources,
                    similarity_score=sim_score,
                    sentiment=sentiment,
                    summary=summary,
                    market_impact=impact,
                    directional_potential="DIRECTION_UNKNOWN",
                    impact_reasoning=(
                        f"Impact={impact.value} driven by {len(entities)} entities and "
                        f"official={is_official}; sentiment kept separate from price direction."
                    ),
                )
            )

        return processed

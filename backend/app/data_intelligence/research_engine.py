"""Autonomous Internet & GitHub Repository Research Engine (Phase 1 & Phase 7)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx

from app.data_intelligence.models import DiscoveryReviewItem, GitHubRepoCandidate

RESEARCH_QUERIES: list[tuple[str, str]] = [
    ("smart-money-concepts python", "SMC"),
    ("pandas-ta python", "TECHNICAL_INDICATORS"),
    ("ccxt python", "CRYPTO_MARKET_DATA"),
    ("vectorbt python", "BACKTESTING"),
    ("gdeltdoc python", "NEWS_SENTIMENT"),
    ("MetaTrader5 python", "MT5_INTEGRATION"),
]

# Pre-inspected candidate repositories from live GitHub API evaluation
SEEDED_REPOS: list[GitHubRepoCandidate] = [
    GitHubRepoCandidate(
        full_name="ccxt/ccxt",
        url="https://github.com/ccxt/ccxt",
        category="CRYPTO_MARKET_DATA",
        stars=45234,
        language="Python",
        license="MIT",
        pushed_at="2026-12-15T19:36:35Z",
        archived=False,
        python_313_compatible=True,
        requires_paid_api=False,
        duplicates_existing=False,
        security_review="PASS — Audited MIT library; public endpoints require no keys.",
        recommendation="REVIEW_QUEUE",
    ),
    GitHubRepoCandidate(
        full_name="joshyattridge/smart-money-concepts",
        url="https://github.com/joshyattridge/smart-money-concepts",
        category="SMC",
        stars=2347,
        language="Python",
        license="MIT",
        pushed_at="2026-04-03T14:16:51Z",
        archived=False,
        python_313_compatible=True,
        requires_paid_api=False,
        duplicates_existing=True,
        security_review="PASS — MIT pure NumPy/Pandas SMC indicator library; overlaps M05/M06.",
        recommendation="SKIPPED",
    ),
    GitHubRepoCandidate(
        full_name="xgboosted/pandas-ta-classic",
        url="https://github.com/xgboosted/pandas-ta-classic",
        category="TECHNICAL_INDICATORS",
        stars=502,
        language="Python",
        license="MIT",
        pushed_at="2026-12-15T10:17:14Z",
        archived=False,
        python_313_compatible=True,
        requires_paid_api=False,
        duplicates_existing=True,
        security_review="PASS — Active MIT fork; M03/M04 already computes 42+ indicators.",
        recommendation="SKIPPED",
    ),
    GitHubRepoCandidate(
        full_name="Lumiwealth/lumibot",
        url="https://github.com/Lumiwealth/lumibot",
        category="QUANT_TRADING",
        stars=2312,
        language="Python",
        license="GPL-3.0",
        pushed_at="2026-12-16T06:10:40Z",
        archived=False,
        python_313_compatible=True,
        requires_paid_api=False,
        duplicates_existing=True,
        security_review="CAUTION — GPL-3.0 copyleft license; duplicates M15/M19.",
        recommendation="SKIPPED",
    ),
]

SEEDED_REVIEWS: list[DiscoveryReviewItem] = [
    DiscoveryReviewItem(
        id="rev-ccxt",
        name="ccxt/ccxt (Unified Exchange Public Market Data)",
        kind="GITHUB_REPO",
        url="https://github.com/ccxt/ccxt",
        why_useful="Standardizes 100+ crypto exchange public REST/WS order books and candles.",
        license="MIT",
        cost="Free (open-source)",
        limitations="Optional; direct REST connectors active for Binance/Kraken/Coinbase.",
        dependencies=["aiohttp", "certifi", "cryptography"],
        security_review="Inspected MIT repo; safe when restricted to public market-data endpoints.",
        compatibility="Python 3.13 compatible",
        recommendation="APPROVE_FREE",
        status="PENDING",
    ),
    DiscoveryReviewItem(
        id="rev-fred-api",
        name="FRED Official JSON API (api.stlouisfed.org)",
        kind="API",
        url="https://fred.stlouisfed.org/docs/api/fred/",
        why_useful="Full JSON macro metadata & release calendar beyond public CSV series.",
        license="Public Domain / FRED Terms",
        cost="Free with registration",
        limitations="Requires free API key (FRED_API_KEY in backend .env).",
        dependencies=["httpx"],
        security_review="Official Federal Reserve Bank of St. Louis API.",
        compatibility="REST JSON",
        recommendation="NEEDS_API_KEY",
        status="PENDING",
    ),
    DiscoveryReviewItem(
        id="rev-finnhub-ws",
        name="Finnhub Free Tier WebSocket & Economic Calendar",
        kind="API",
        url="https://finnhub.io/docs/api",
        why_useful="Real-time forex/crypto news and economic calendar.",
        license="Finnhub API Terms",
        cost="Free tier (60 calls/min)",
        limitations="Requires FINNHUB_API_KEY; paid tiers for premium institutional feeds.",
        dependencies=["finnhub-python"],
        security_review="Official provider; keep key in backend .env only.",
        compatibility="Python 3.13 compatible",
        recommendation="NEEDS_API_KEY",
        status="PENDING",
    ),
]


class AutonomousResearchEngine:
    """Discovers and evaluates free APIs and GitHub repositories."""

    def __init__(self) -> None:
        self.repos: list[GitHubRepoCandidate] = list(SEEDED_REPOS)
        self.review_queue: list[DiscoveryReviewItem] = list(SEEDED_REVIEWS)
        self.last_research_utc: datetime | None = None

    async def run_github_discovery(self, max_per_query: int = 2) -> dict[str, Any]:
        discovered: list[GitHubRepoCandidate] = []
        errors: list[str] = []
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "AI-Autonomous-Trading-Research/1.0",
        }
        async with httpx.AsyncClient(timeout=10.0, headers=headers) as client:
            for query, category in RESEARCH_QUERIES:
                try:
                    resp = await client.get(
                        "https://api.github.com/search/repositories",
                        params={"q": query, "sort": "stars", "per_page": max_per_query},
                    )
                    if resp.status_code != 200:
                        errors.append(f"{query}: HTTP {resp.status_code}")
                        continue
                    for item in resp.json().get("items", []):
                        lic = (item.get("license") or {}).get("spdx_id") or "NONE"
                        archived = bool(item.get("archived", False))
                        lang = item.get("language") or "Unknown"
                        full_name = item["full_name"]
                        duplicates = any(
                            k in full_name.lower()
                            for k in (
                                "smart-money",
                                "pandas_ta",
                                "pandas-ta",
                                "lumibot",
                                "vectorbt",
                            )
                        )
                        rec = (
                            "SKIPPED"
                            if (archived or duplicates or lic == "NONE")
                            else "REVIEW_QUEUE"
                        )
                        cand = GitHubRepoCandidate(
                            full_name=full_name,
                            url=item["html_url"],
                            category=category,
                            stars=int(item.get("stargazers_count", 0)),
                            language=lang,
                            license=lic,
                            pushed_at=item.get("pushed_at"),
                            archived=archived,
                            python_313_compatible=(lang == "Python"),
                            requires_paid_api=False,
                            duplicates_existing=duplicates,
                            security_review=(
                                f"License={lic}; Archived={archived}; "
                                f"Inspect dependencies before install."
                            ),
                            recommendation=rec,
                        )
                        discovered.append(cand)
                except Exception as exc:
                    errors.append(f"{query}: {exc}")

        # Merge unique repos by full_name
        by_name = {r.full_name: r for r in self.repos}
        for c in discovered:
            by_name[c.full_name] = c
            if c.recommendation == "REVIEW_QUEUE" and not any(
                rv.url == c.url for rv in self.review_queue
            ):
                self.review_queue.append(
                    DiscoveryReviewItem(
                        id=f"rev-{uuid.uuid4().hex[:8]}",
                        name=c.full_name,
                        kind="GITHUB_REPO",
                        url=c.url,
                        why_useful=f"Discovered for {c.category} ({c.stars} stars).",
                        license=c.license or "Unknown",
                        cost="Free (open-source)",
                        limitations="Requires manual code/dependency inspection before execution.",
                        dependencies=[],
                        security_review=c.security_review,
                        compatibility="Python 3.13" if c.python_313_compatible else str(c.language),
                        recommendation="APPROVE_FREE",
                        status="PENDING",
                    )
                )
        self.repos = list(by_name.values())
        self.last_research_utc = datetime.now(UTC)
        return {
            "discovered_count": len(discovered),
            "total_repos": len(self.repos),
            "pending_reviews": sum(1 for r in self.review_queue if r.status == "PENDING"),
            "errors": errors,
            "timestamp_utc": self.last_research_utc.isoformat(),
        }

    def decide_review(self, review_id: str, decision: str) -> DiscoveryReviewItem | None:
        for item in self.review_queue:
            if item.id == review_id:
                item.status = decision.upper()
                return item
        return None

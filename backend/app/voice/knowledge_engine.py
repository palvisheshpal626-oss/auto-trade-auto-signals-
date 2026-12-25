"""Universal Knowledge & RAG Engine for MOTI Voice Assistant (Local + External Sources)."""

from __future__ import annotations

import hashlib
import math
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

DEFAULT_KNOWLEDGE_CATEGORIES: tuple[str, ...] = (
    "General Knowledge",
    "Science",
    "Technology",
    "Programming",
    "Mathematics",
    "Education",
    "Business",
    "Finance",
    "Trading",
    "Forex",
    "Cryptocurrency",
    "Artificial Intelligence",
    "History",
    "Geography",
    "Daily Life",
    "User Project Knowledge",
)

SOURCE_RELIABILITY_WEIGHTS: dict[str, float] = {
    "official_docs": 1.35,
    "user_project": 1.30,
    "wikipedia": 1.15,
    "wikidata": 1.10,
    "stackexchange": 1.10,
    "github_readme": 1.05,
    "curated_offline": 1.00,
}

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_+#.-]{2,}")
_STOPWORDS: frozenset[str] = frozenset({
    "the", "is", "are", "was", "were", "be", "been", "being", "am",
    "do", "does", "did", "done", "doing", "can", "could", "will", "would",
    "shall", "should", "may", "might", "must", "have", "has", "had",
    "what", "which", "who", "whom", "whose", "where", "when", "why", "how",
    "this", "that", "these", "those", "it", "its", "they", "them", "their",
    "we", "our", "you", "your", "he", "she", "him", "her", "his", "me", "my",
    "and", "or", "but", "if", "then", "than", "so", "for", "of", "in", "on",
    "at", "to", "from", "by", "with", "about", "as", "into", "like", "through",
    "work", "works", "working", "explain", "tell", "define", "mean", "means",
    "kya", "hai", "hain", "kaise", "kaam", "karta", "karti", "batao", "bataiye",
    "aur", "ya", "mein", "se", "ko", "ka", "ki", "ke", "ye", "woh", "iske", "bare",
})


def _tokenize(text: str) -> list[str]:
    tokens = [t.lower() for t in _TOKEN_RE.findall(text or "")]
    filtered = [t for t in tokens if t not in _STOPWORDS]
    return filtered or tokens


class KnowledgeDocument(BaseModel):
    doc_id: str
    title: str
    content: str
    category: str = "General Knowledge"
    source_type: str = "curated_offline"
    source_url: str | None = None
    license_name: str | None = None
    published_or_updated: str | None = None
    content_hash: str
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class RetrievedChunk(BaseModel):
    doc_id: str
    title: str
    snippet: str
    category: str
    source_type: str
    source_url: str | None = None
    score: float
    published_or_updated: str | None = None


class UniversalKnowledgeEngine:
    """SQLite-backed RAG engine with 16+ categories, deduplication, and multi-source external retrieval."""

    def __init__(self, sqlite_store: Any = None, project_root: Path | None = None) -> None:
        self.sqlite = sqlite_store
        self.project_root = project_root or Path(__file__).resolve().parents[3]
        self.categories: set[str] = set(DEFAULT_KNOWLEDGE_CATEGORIES)
        self.docs: dict[str, KnowledgeDocument] = {}
        self._hashes: set[str] = set()
        self._ensure_tables()
        self._load_from_sqlite()
        if not self.docs:
            self.seed_default_and_project_knowledge()

    def _ensure_tables(self) -> None:
        if self.sqlite is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS voice_knowledge_docs (
                        doc_id TEXT PRIMARY KEY,
                        content_hash TEXT UNIQUE NOT NULL,
                        category TEXT NOT NULL,
                        source_type TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        created_at_utc TEXT NOT NULL
                    );
                    """
                )
        except Exception:
            pass

    def _load_from_sqlite(self) -> None:
        if self.sqlite is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                rows = conn.execute("SELECT payload_json FROM voice_knowledge_docs;").fetchall()
                for r in rows:
                    doc = KnowledgeDocument.model_validate_json(r[0])
                    self.docs[doc.doc_id] = doc
                    self._hashes.add(doc.content_hash)
                    self.categories.add(doc.category)
        except Exception:
            pass

    def ingest_document(
        self,
        *,
        title: str,
        content: str,
        category: str = "General Knowledge",
        source_type: str = "curated_offline",
        source_url: str | None = None,
        license_name: str | None = None,
        published_or_updated: str | None = None,
    ) -> dict[str, Any]:
        """Validate, deduplicate by SHA-256, and index a knowledge document."""
        clean_title = (title or "").strip()
        clean_content = (content or "").strip()
        if len(clean_title) < 2 or len(clean_content) < 15:
            return {"accepted": False, "reason": "INVALID_DOCUMENT_TOO_SHORT"}

        clean_cat = (category or "General Knowledge").strip()
        self.categories.add(clean_cat)
        c_hash = hashlib.sha256(f"{clean_title.lower()}\n{clean_content}".encode("utf-8")).hexdigest()
        if c_hash in self._hashes:
            return {"accepted": False, "reason": "DUPLICATE_DOCUMENT", "content_hash": c_hash}

        doc_id = f"kdoc_{c_hash[:12]}"
        doc = KnowledgeDocument(
            doc_id=doc_id,
            title=clean_title,
            content=clean_content[:8000],
            category=clean_cat,
            source_type=source_type,
            source_url=source_url,
            license_name=license_name,
            published_or_updated=published_or_updated,
            content_hash=c_hash,
        )
        self.docs[doc_id] = doc
        self._hashes.add(c_hash)
        if self.sqlite is not None:
            try:
                with self.sqlite.transaction() as conn:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO voice_knowledge_docs
                            (doc_id, content_hash, category, source_type, payload_json, created_at_utc)
                        VALUES (?, ?, ?, ?, ?, ?);
                        """,
                        (
                            doc.doc_id,
                            doc.content_hash,
                            doc.category,
                            doc.source_type,
                            doc.model_dump_json(),
                            doc.created_at_utc,
                        ),
                    )
            except Exception:
                pass
        return {"accepted": True, "doc_id": doc_id, "category": clean_cat}

    def clear_index(self) -> None:
        self.docs.clear()
        self._hashes.clear()
        if self.sqlite is not None:
            try:
                with self.sqlite.transaction() as conn:
                    conn.execute("DELETE FROM voice_knowledge_docs;")
            except Exception:
                pass

    def seed_default_and_project_knowledge(self) -> int:
        """Seed multi-domain knowledge cards + local User Project docs (M01-M24 reports)."""
        added = 0
        curated: list[tuple[str, str, str, str, str | None]] = [
            (
                "Artificial Intelligence Overview",
                "Artificial Intelligence (AI) is the simulation of human-like intelligence in machines that learn from data, recognize patterns, reason, and make decisions. Modern AI uses machine learning and neural networks trained on examples, and can be built in Python using scikit-learn, PyTorch, or Hugging Face Transformers.",
                "Artificial Intelligence",
                "curated_offline",
                "https://en.wikipedia.org/wiki/Artificial_intelligence",
            ),
            (
                "Python Programming & FastAPI",
                "Python is a high-level, interpreted language used for AI/ML, data science, automation, and backend APIs. Official FastAPI apps define typed @app.get or @app.post routes with Pydantic models and run via uvicorn.",
                "Programming",
                "official_docs",
                "https://docs.python.org/3/",
            ),
            (
                "React & Next.js Web Architecture",
                "React builds interactive UI components using state and hooks, while Next.js adds App Router, server/client rendering, routing, and API integration for TypeScript web applications.",
                "Technology",
                "official_docs",
                "https://nextjs.org/docs",
            ),
            (
                "MDN Web Docs: HTTP, REST & WebSockets",
                "MDN Web Docs documents standard web APIs including Fetch, WebSockets for real-time bidirectional streaming, Web Audio API for browser sound synthesis, and REST status codes.",
                "Technology",
                "official_docs",
                "https://developer.mozilla.org/",
            ),
            (
                "Mathematics: Expectancy, Profit Factor & Drawdown",
                "Trading expectancy equals (WinRate * AvgWin) - (LossRate * AvgLoss). Profit Factor equals Gross Profit divided by Gross Loss. Maximum Drawdown measures the largest peak-to-trough equity decline.",
                "Mathematics",
                "curated_offline",
                None,
            ),
            (
                "Science: Scientific Method & Statistical Hypothesis Testing",
                "Empirical science tests falsifiable hypotheses using out-of-sample experiments, confidence intervals, and control groups to avoid false positives and overfitting.",
                "Science",
                "curated_offline",
                None,
            ),
            (
                "Forex Market Structure & Pips",
                "Forex (foreign exchange) trades currency pairs like EUR/USD and GBP/USD 24 hours a day Monday through Friday across Asian, London, and New York sessions. Position risk depends on stop distance, lot size, contract size, and broker tick value.",
                "Forex",
                "curated_offline",
                None,
            ),
            (
                "Cryptocurrency Basics",
                "Cryptocurrencies such as Bitcoin and Ethereum use decentralized cryptographic ledgers (blockchains). Spot and CFD crypto instruments often exhibit higher volatility and wider spreads than major Forex pairs.",
                "Cryptocurrency",
                "curated_offline",
                None,
            ),
            (
                "Finance & Risk Management Principles",
                "Sound finance prioritizes capital preservation: limiting per-trade risk (e.g., 0.4% of equity), enforcing daily drawdown stops, and accounting for spread, commission, and slippage before judging returns.",
                "Finance",
                "curated_offline",
                None,
            ),
            (
                "Trading: Walk-Forward Validation & Overfitting",
                "Purged Walk-Forward Cross-Validation evaluates a trading strategy on strictly unseen future data folds with an embargo gap to prevent look-ahead bias and overfitting.",
                "Trading",
                "curated_offline",
                None,
            ),
            (
                "Business & Decision Making",
                "Effective business execution relies on measurable KPIs, unit economics, risk-adjusted ROI, and iterative feedback loops rather than unverified assumptions.",
                "Business",
                "curated_offline",
                None,
            ),
            (
                "Education & Learning Techniques",
                "Active recall, spaced repetition, and breaking complex subjects into first principles accelerate deep understanding in mathematics, programming, and finance.",
                "Education",
                "curated_offline",
                None,
            ),
            (
                "History & Geography: Global Financial Centers",
                "Major global financial hubs—London, New York, Tokyo, Frankfurt, and Singapore—developed around maritime and telegraph trade routes, shaping modern overlapping Forex trading sessions.",
                "History",
                "curated_offline",
                None,
            ),
            (
                "Geography: Time Zones & Market Sessions",
                "UTC coordinates global financial sessions: Tokyo (00:00–09:00 UTC), London (07:00–16:00 UTC), and New York (12:00–21:00 UTC), with peak Forex liquidity during the London–NY overlap.",
                "Geography",
                "curated_offline",
                None,
            ),
            (
                "Daily Life: Productivity & Focus",
                "Structured daily routines, clear prioritization, regular breaks, and calm objective review help maintain consistency in engineering and daily life.",
                "Daily Life",
                "curated_offline",
                None,
            ),
            (
                "General Knowledge: How APIs Work",
                "An API (Application Programming Interface) defines structured endpoints and data contracts so software components—such as a Next.js frontend and a FastAPI backend—can communicate reliably.",
                "General Knowledge",
                "curated_offline",
                None,
            ),
            (
                "User Project: M01-M24 AI Autonomous Trading Terminal Architecture",
                "The user's AI Autonomous Trading Terminal (E:\\AI tool for tr) integrates M01 MT5 Market Data, M02 Multi-Market Scanner, M03-M08 TA/SMC/OrderFlow, M09-M10 News/Macro, M11 AI Agents, M12-M14 Strategies, M15-M16 Backtesting/Optuna, M17 Paper Trading, M18 25-Rule Risk Firewall, M19 MT5_DEMO Execution, M20-M24 Analytics/Self-Learning/Logs, plus ForwardTestMonitor for frozen VOL_EXPANSION_BREAKOUT (XAUUSD H1) and MultiPairForexScanner.",
                "User Project Knowledge",
                "user_project",
                None,
            ),
        ]
        for title, content, cat, stype, url in curated:
            r = self.ingest_document(
                title=title,
                content=content,
                category=cat,
                source_type=stype,
                source_url=url,
                license_name="Permitted Built-in / Project",
            )
            if r.get("accepted"):
                added += 1

        # Ingest local project markdown reports (docs/*.md)
        docs_dir = self.project_root / "docs"
        if docs_dir.exists():
            for md_path in sorted(docs_dir.glob("*.md"))[:20]:
                try:
                    txt = md_path.read_text(encoding="utf-8", errors="ignore").strip()
                    if len(txt) < 40:
                        continue
                    r = self.ingest_document(
                        title=f"Project Report: {md_path.stem}",
                        content=txt[:3500],
                        category="User Project Knowledge",
                        source_type="user_project",
                        source_url=str(md_path),
                        published_or_updated=datetime.fromtimestamp(
                            md_path.stat().st_mtime, tz=UTC
                        ).date().isoformat(),
                    )
                    if r.get("accepted"):
                        added += 1
                except Exception:
                    continue
        return added

    def search_local(
        self,
        query: str,
        *,
        top_k: int = 3,
        category: str | None = None,
        exclude_project_docs: bool = False,
    ) -> list[RetrievedChunk]:
        """Rank local knowledge documents by token overlap, IDF-like specificity, and source reliability."""
        q_tokens = _tokenize(query)
        if not q_tokens or not self.docs:
            return []

        docs_pool = [
            d
            for d in self.docs.values()
            if (category is None or d.category.lower() == category.lower())
            and (not exclude_project_docs or d.source_type != "user_project")
        ]
        if not docs_pool:
            return []

        n_docs = len(docs_pool)
        df: dict[str, int] = {}
        for d in docs_pool:
            d_set = set(_tokenize(d.title + " " + d.content))
            for qt in set(q_tokens):
                if qt in d_set:
                    df[qt] = df.get(qt, 0) + 1

        scored: list[RetrievedChunk] = []
        for d in docs_pool:
            t_tokens = set(_tokenize(d.title))
            c_tokens = _tokenize(d.content)
            c_set = set(c_tokens)
            raw_score = 0.0
            for qt in set(q_tokens):
                if qt in t_tokens or qt in c_set:
                    idf = math.log(1.0 + (n_docs / max(1, df.get(qt, 1))))
                    tf_boost = 2.0 if qt in t_tokens else 1.0
                    raw_score += idf * tf_boost
            if raw_score <= 0.0:
                continue
            rel_w = SOURCE_RELIABILITY_WEIGHTS.get(d.source_type, 1.0)
            final_score = round(raw_score * rel_w, 4)
            # Extract most relevant snippet
            sentences = re.split(r"(?<=[.!?])\s+", d.content.replace("\n", " "))
            best_sent = max(
                sentences,
                key=lambda s: sum(1 for qt in set(q_tokens) if qt in s.lower()),
                default=d.content[:260],
            )
            scored.append(
                RetrievedChunk(
                    doc_id=d.doc_id,
                    title=d.title,
                    snippet=best_sent.strip()[:340],
                    category=d.category,
                    source_type=d.source_type,
                    source_url=d.source_url,
                    score=final_score,
                    published_or_updated=d.published_or_updated,
                )
            )
        scored.sort(key=lambda x: x.score, reverse=True)
        return scored[:top_k]

    @staticmethod
    def _extract_subject(query: str) -> tuple[str, list[str]]:
        q = re.sub(
            r"^(what\s+is|what\s+are|who\s+was|who\s+is|explain|tell\s+me\s+about|how\s+does|how\s+to|define|describe|kya\s+hai|samjhao|batao)\s+",
            "",
            (query or "").strip(),
            flags=re.I,
        ).strip(" ?.!\"'")
        stop = {"the", "a", "an", "of", "in", "on", "for", "to", "and", "or", "is", "was", "are", "with", "about", "by", "detail", "detailed"}
        toks = [t.lower() for t in re.findall(r"[a-zA-Z0-9]+", q) if t.lower() not in stop and len(t) >= 2]
        return q or query.strip(), toks

    @classmethod
    def _is_relevant_chunk(cls, query: str, chunk: RetrievedChunk) -> bool:
        subject, toks = cls._extract_subject(query)
        if not toks:
            return True
        hay = f"{chunk.title} {chunk.snippet}".lower()
        title_l = chunk.title.lower()
        if re.search(r"(may refer to|most often refers to|disambiguation)", hay):
            return False
        if subject.lower() in title_l:
            return True
        matched = sum(1 for t in toks if re.search(rf"\b{re.escape(t)}\b", hay))
        title_matched = sum(1 for t in toks if re.search(rf"\b{re.escape(t)}\b", title_l))
        if len(toks) >= 2:
            return title_matched >= 2 or (title_matched >= 1 and matched >= len(toks)) or (matched / len(toks)) >= 0.75
        return matched >= 1

    async def search_external(self, query: str, *, intent_hint: str = "general") -> list[RetrievedChunk]:
        """Query reliable external APIs (Wikipedia, Wikidata, StackExchange, GitHub README/meta) with relevance validation."""
        subject, _ = self._extract_subject(query)
        clean_q = subject
        if not clean_q:
            return []

        results: list[RetrievedChunk] = []
        headers = {"User-Agent": "AITS-MOTI-KnowledgeEngine/1.0"}
        try:
            async with httpx.AsyncClient(timeout=4.5, headers=headers) as client:
                # 1. Programming / Technology -> Stack Exchange API + GitHub metadata
                is_tech = intent_hint == "tech" or any(
                    k in query.lower()
                    for k in ("python", "fastapi", "react", "next.js", "javascript", "sql", "api", "github", "docker", "code", "bug", "error")
                )
                if is_tech:
                    try:
                        se = await client.get(
                            "https://api.stackexchange.com/2.3/search/advanced",
                            params={"order": "desc", "sort": "relevance", "q": clean_q, "site": "stackoverflow", "pagesize": 2},
                        )
                        if se.status_code == 200:
                            for item in (se.json().get("items") or [])[:2]:
                                if item.get("is_answered"):
                                    results.append(
                                        RetrievedChunk(
                                            doc_id=f"ext_se_{item.get('question_id')}",
                                            title=str(item.get("title") or "Stack Overflow"),
                                            snippet=f"Stack Overflow ({item.get('answer_count', 0)} answers, score {item.get('score', 0)}): {item.get('title')}",
                                            category="Programming",
                                            source_type="stackexchange",
                                            source_url=item.get("link"),
                                            score=3.2,
                                        )
                                    )
                    except Exception:
                        pass

                    try:
                        gh = await client.get(
                            "https://api.github.com/search/repositories",
                            params={"q": clean_q, "sort": "stars", "per_page": 1},
                        )
                        if gh.status_code == 200:
                            items = gh.json().get("items") or []
                            if items:
                                repo = items[0]
                                lic = (repo.get("license") or {}).get("spdx_id")
                                if lic and lic != "NOASSERTION":
                                    results.append(
                                        RetrievedChunk(
                                            doc_id=f"ext_gh_{repo.get('id')}",
                                            title=str(repo.get("full_name") or "GitHub Repo"),
                                            snippet=f"{repo.get('description') or ''} (Stars: {repo.get('stargazers_count', 0)}, License: {lic})".strip(),
                                            category="Technology",
                                            source_type="github_readme",
                                            source_url=repo.get("html_url"),
                                            score=2.9,
                                            published_or_updated=str(repo.get("updated_at") or "")[:10] or None,
                                        )
                                    )
                    except Exception:
                        pass

                # 2. Wikipedia Search + Summary API (search by extracted subject + validate relevance)
                try:
                    ws = await client.get(
                        "https://en.wikipedia.org/w/api.php",
                        params={"action": "opensearch", "search": subject, "limit": 3, "format": "json"},
                    )
                    titles = ws.json()[1] if ws.status_code == 200 and len(ws.json()) > 1 else [subject]
                    # Prefer exact subject title match first (e.g. "Howard Hughes" over "Howard Hughes (journalist)")
                    titles = sorted(titles, key=lambda x: (0 if str(x).strip().lower() == subject.lower() else 1))
                    for t in titles[:3]:
                        rw = await client.get(
                            f"https://en.wikipedia.org/api/rest_v1/page/summary/{str(t).replace(' ', '_')}"
                        )
                        if rw.status_code == 200:
                            wd = rw.json()
                            ext = str(wd.get("extract") or "").strip()
                            if ext and not re.search(r"(may refer to|most often refers to)", ext.lower()):
                                cand = RetrievedChunk(
                                    doc_id=f"ext_wiki_{wd.get('pageid', '0')}",
                                    title=str(wd.get("title") or t),
                                    snippet=ext[:340],
                                    category="General Knowledge",
                                    source_type="wikipedia",
                                    source_url=(wd.get("content_urls") or {}).get("desktop", {}).get("page"),
                                    score=3.5,
                                    published_or_updated=str(wd.get("timestamp") or "")[:10] or None,
                                )
                                if self._is_relevant_chunk(query, cand):
                                    results.append(cand)
                                    break
                except Exception:
                    pass

                # 3. Wikidata Entity Search fallback (subject-validated)
                if not results:
                    try:
                        wk = await client.get(
                            "https://www.wikidata.org/w/api.php",
                            params={"action": "wbsearchentities", "search": subject, "language": "en", "format": "json", "limit": 2},
                        )
                        if wk.status_code == 200:
                            ents = wk.json().get("search") or []
                            for ent in ents:
                                if ent.get("description"):
                                    cand = RetrievedChunk(
                                        doc_id=f"ext_wd_{ent.get('id')}",
                                        title=str(ent.get("label") or subject),
                                        snippet=str(ent.get("description")),
                                        category="General Knowledge",
                                        source_type="wikidata",
                                        source_url=ent.get("concepturi"),
                                        score=2.6,
                                    )
                                    if self._is_relevant_chunk(query, cand):
                                        results.append(cand)
                                        break
                    except Exception:
                        pass
        except Exception:
            return []

        results.sort(key=lambda r: r.score, reverse=True)
        return results

    async def answer_with_rag(
        self,
        query: str,
        *,
        language: str = "ENGLISH",
        services: Any = None,
        allow_external: bool = True,
        exclude_project_docs: bool = False,
    ) -> dict[str, Any]:
        """Full RAG pipeline: local search -> optional external retrieval -> clean English synthesis + citations."""
        local_hits = [
            c for c in self.search_local(query, top_k=3, exclude_project_docs=exclude_project_docs)
            if self._is_relevant_chunk(query, c)
        ]
        ext_hits: list[RetrievedChunk] = []
        if allow_external and (not local_hits or local_hits[0].score < 2.2):
            try:
                ext_hits = await self.search_external(query)
            except Exception:
                ext_hits = []

        combined = sorted(local_hits + ext_hits, key=lambda c: c.score, reverse=True)[:4]
        if not combined:
            return {"found": False, "answer": None, "citations": []}

        citations = [
            {
                "title": c.title,
                "category": c.category,
                "source_type": c.source_type,
                "source_url": c.source_url,
                "published_or_updated": c.published_or_updated,
            }
            for c in combined
        ]

        # Optional local Ollama LLM synthesis via M11 gateway (if running)
        ai_eng = getattr(services, "ai_engine", None) if services is not None else None
        gw = getattr(ai_eng, "llm_gateway", None) if ai_eng is not None else None
        if gw is not None and getattr(ai_eng, "hardware", None) and getattr(ai_eng.hardware, "ollama_installed", False):
            try:
                ctx_block = "\n".join(f"- [{c.title}] ({c.source_type}): {c.snippet}" for c in combined)
                prompt = (
                    f"Answer the user's question accurately in {language} using ONLY the verified context below. "
                    f"Be concise (2-4 sentences). Question: {query}\n\nContext:\n{ctx_block}"
                )
                llm_txt = await gw.generate(prompt)
                if llm_txt and len(llm_txt.strip()) > 10:
                    return {"found": True, "answer": llm_txt.strip(), "citations": citations, "mode": "RAG_LLM"}
            except Exception:
                pass

        # Grounded deterministic synthesis from top retrieved chunk (no raw metadata/report titles appended)
        top = combined[0]
        ans = re.sub(r"[#*`]+", "", top.snippet).strip()
        ans = re.sub(r"\s{2,}", " ", ans)
        return {"found": True, "answer": ans, "citations": citations, "mode": "RAG_GROUNDED"}

    def stats(self) -> dict[str, Any]:
        by_cat: dict[str, int] = {}
        for d in self.docs.values():
            by_cat[d.category] = by_cat.get(d.category, 0) + 1
        return {
            "total_documents": len(self.docs),
            "categories_count": len(self.categories),
            "categories": sorted(self.categories),
            "documents_by_category": by_cat,
        }

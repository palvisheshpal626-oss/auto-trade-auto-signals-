"""Tests for UniversalKnowledgeEngine, Multi-Turn Coreference, Scrubbing & Voice RAG Integration."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.persistence.sqlite_store import SQLiteStore
from app.voice.intelligence import VoiceContextManager, VoiceIntelligenceService
from app.voice.knowledge_engine import DEFAULT_KNOWLEDGE_CATEGORIES, UniversalKnowledgeEngine


def test_knowledge_validation_dedup_empty_and_restart_recovery(tmp_path: Path) -> None:
    db = SQLiteStore(db_path=tmp_path / "voice_kb.db")
    db.initialize()
    kn = UniversalKnowledgeEngine(sqlite_store=db, project_root=Path(r"E:\AI tool for tr"))
    st = kn.stats()
    assert st["categories_count"] >= len(DEFAULT_KNOWLEDGE_CATEGORIES)
    assert st["total_documents"] >= 17

    # Invalid / empty doc rejected
    bad = kn.ingest_document(title="A", content="short")
    assert bad["accepted"] is False
    assert bad["reason"] == "INVALID_DOCUMENT_TOO_SHORT"

    # Custom dynamic category + duplicate rejection
    ok = kn.ingest_document(
        title="Custom Quant Note",
        content="ATR volatility contraction precedes expansion breakouts on XAUUSD H1.",
        category="Custom Quant",
        source_type="user_project",
        source_url="https://example.local/quant",
    )
    assert ok["accepted"] is True
    dup = kn.ingest_document(
        title="Custom Quant Note",
        content="ATR volatility contraction precedes expansion breakouts on XAUUSD H1.",
        category="Custom Quant",
    )
    assert dup["accepted"] is False
    assert dup["reason"] == "DUPLICATE_DOCUMENT"

    # Restart recovery from same SQLite DB
    kn2 = UniversalKnowledgeEngine(sqlite_store=db, project_root=Path(r"E:\AI tool for tr"))
    assert "Custom Quant" in kn2.categories
    hits = kn2.search_local("ATR volatility contraction XAUUSD")
    assert hits and hits[0].source_url == "https://example.local/quant"

    # Empty knowledge base behavior
    kn2.clear_index()
    assert kn2.stats()["total_documents"] == 0
    assert kn2.search_local("Python") == []


def test_conversation_memory_coreference_scrubbing_and_clear() -> None:
    cm = VoiceContextManager()
    cm.record_turn(
        "s1",
        "What is artificial intelligence? password=MySecretPassword123",
        "AI is intelligence demonstrated by machines.",
        "GENERAL_KNOWLEDGE",
        topic="artificial intelligence",
    )
    ctx = cm.get("s1")
    assert "MySecretPassword123" not in ctx["turns"][0]["query"]
    assert "[REDACTED]" in ctx["turns"][0]["query"]

    resolved1 = cm.resolve_followup_query("s1", "How does it work?")
    assert "artificial intelligence" in resolved1.lower()
    resolved2 = cm.resolve_followup_query("s1", "Can I build it?")
    assert "artificial intelligence" in resolved2.lower()

    cm.clear("s1")
    assert cm.get("s1")["turns"] == []


@pytest.mark.asyncio
async def test_voice_rag_multilingual_citations_and_external_failure_fallback(tmp_path: Path, monkeypatch) -> None:
    db = SQLiteStore(db_path=tmp_path / "voice_rag.db")
    db.initialize()
    svc = VoiceIntelligenceService()
    services = SimpleNamespace(sqlite=db, ai_engine=None, mt5=None)

    # 1. General Knowledge + Multi-turn follow-up
    r1 = await svc.handle_query(services, query="What is artificial intelligence?", session_id="t1", speak=False)
    assert r1["answer"]
    r2 = await svc.handle_query(services, query="How does it work?", session_id="t1", speak=False)
    assert "artificial intelligence" in r2["answer"].lower() or "neural" in r2["answer"].lower() or "machine" in r2["answer"].lower()

    # 2. Hinglish / Hindi query
    r_hi = await svc.handle_query(services, query="Python kya hai batao?", session_id="t2", language="HINGLISH", speak=False)
    assert "python" in r_hi["answer"].lower()

    # 3. External failure graceful fallback (simulate httpx failure)
    kn = svc.get_knowledge(services)
    async def _fail_ext(*args, **kwargs):
        raise RuntimeError("network offline")
    monkeypatch.setattr(kn, "search_external", _fail_ext)
    res_off = await kn.answer_with_rag("completelyunknownxyzterm999", allow_external=True)
    assert res_off["found"] is False

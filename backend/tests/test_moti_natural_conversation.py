"""20-Scenario Acceptance Tests for MOTI Natural English Conversation, Vishesh Greeting & Document Routing."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.persistence.sqlite_store import SQLiteStore
from app.voice.intelligence import VoiceIntelligenceService, _sanitize_and_validate_english_response


def _make_services(tmp_path: Path) -> SimpleNamespace:
    db = SQLiteStore(db_path=tmp_path / "moti_conv.db")
    db.initialize()
    mt5 = MagicMock()
    mt5.health_check.return_value = {
        "status": "connected",
        "connected": True,
        "account": {"login": 5060453829, "server": "MetaQuotes-Demo", "balance": 96033.43, "equity": 96033.43, "currency": "USD"},
    }
    mt5.get_account_info.return_value = {"login": 5060453829, "balance": 96033.43, "equity": 96033.43, "currency": "USD"}
    ac = MagicMock()
    ac.get_status.return_value = {
        "state": "RUNNING",
        "effective_state": "COOLDOWN",
        "worker_status": {"label": "RUNNING"},
        "fund_manager": {"cycles_completed": 2, "scans_completed": 2, "open_positions_count": 0},
    }
    return SimpleNamespace(sqlite=db, mt5=mt5, autonomous_controller=ac, execution=None, ai_engine=None)


@pytest.mark.asyncio
async def test_moti_20_scenarios_english_only_vishesh_and_routing(tmp_path: Path) -> None:
    svc = VoiceIntelligenceService()
    services = _make_services(tmp_path)

    # 1. New session greeting uses Vishesh; second greeting does NOT repeat full initial greeting
    g1 = await svc.handle_query(services, query="Hey Moti", session_id="vishesh_1", speak=False)
    assert g1["language"] == "ENGLISH"
    assert g1["answer"].startswith("Hi Vishesh!")
    assert "I'm MOTI, your personal AI assistant" in g1["answer"]

    g2 = await svc.handle_query(services, query="Hello", session_id="vishesh_1", speak=False)
    assert g2["language"] == "ENGLISH"
    assert "I'm MOTI, your personal AI assistant" not in g2["answer"]

    # 2 & 3. Normal conversation without PDF retrieval
    r_how = await svc.handle_query(services, query="How are you?", session_id="vishesh_1", speak=False)
    assert "great" in r_how["answer"].lower() and "vishesh" in r_how["answer"].lower()
    assert "Project Report" not in r_how["answer"]

    r_doing = await svc.handle_query(services, query="What are you doing?", session_id="vishesh_1", speak=False)
    assert "Project Report" not in r_doing["answer"]
    assert r_doing["language"] == "ENGLISH"

    # 4. General question (AI) — clean English, no Project Report or raw metadata
    r_ai = await svc.handle_query(services, query="Explain artificial intelligence.", session_id="vishesh_1", speak=False)
    assert r_ai["language"] == "ENGLISH"
    assert "Project Report" not in r_ai["answer"]
    assert "chunk_id" not in r_ai["answer"]

    # 5. Teach me Python (English & Hinglish input -> English output)
    r_py1 = await svc.handle_query(services, query="Teach me Python.", session_id="vishesh_2", speak=False)
    assert r_py1["language"] == "ENGLISH"
    assert "step by step" in r_py1["answer"].lower()

    r_py2 = await svc.handle_query(services, query="Mujhe Python sikhao.", session_id="vishesh_3", speak=False)
    assert r_py2["language"] == "ENGLISH"
    assert "step by step" in r_py2["answer"].lower()

    # 6. RSI + contextual follow-ups
    r_rsi = await svc.handle_query(services, query="What is RSI?", session_id="vishesh_4", speak=False)
    assert "relative strength index" in r_rsi["answer"].lower()
    r_rsi_f1 = await svc.handle_query(services, query="How is it calculated?", session_id="vishesh_4", speak=False)
    assert r_rsi_f1["language"] == "ENGLISH"
    r_rsi_f2 = await svc.handle_query(services, query="What is its use in trading?", session_id="vishesh_4", speak=False)
    assert r_rsi_f2["language"] == "ENGLISH"

    # 7. Document-specific question (M18 Risk Firewall)
    r_doc = await svc.handle_query(services, query="Explain M18 Risk Firewall.", session_id="vishesh_5", speak=False)
    assert r_doc["language"] == "ENGLISH"
    assert "document_name=" not in r_doc["answer"]
    assert "chunk_id=" not in r_doc["answer"]

    # 8 & 9. MT5 Balance & Autonomous status
    r_bal = await svc.handle_query(services, query="What is my current MT5 balance?", session_id="vishesh_5", speak=False)
    assert r_bal["language"] == "ENGLISH"
    r_auto = await svc.handle_query(services, query="Has autonomous trading started?", session_id="vishesh_5", speak=False)
    assert r_auto["language"] == "ENGLISH"
    assert "COOLDOWN" in r_auto["answer"]

    # 10 & 12 & 13. Hindi/Hinglish inputs -> English-only output
    r_hi = await svc.handle_query(services, query="Kya kar rahi ho?", session_id="vishesh_6", language="HINGLISH", speak=False)
    assert r_hi["language"] == "ENGLISH"
    assert "Vishesh" in r_hi["answer"]

    r_hi_dev = await svc.handle_query(services, query="आप कैसे हो?", session_id="vishesh_7", language="HINDI", speak=False)
    assert r_hi_dev["language"] == "ENGLISH"

    # 11. Metadata sanitization check
    cleaned = _sanitize_and_validate_english_response("document_name=arch.md chunk_id=c12 EURUSD is a major pair.")
    assert "document_name=" not in cleaned
    assert "chunk_id=" not in cleaned
    assert "EURUSD" in cleaned


@pytest.mark.asyncio
async def test_moti_9_cases_personalized_greeting_and_no_generic_fallback(tmp_path: Path) -> None:
    svc = VoiceIntelligenceService()
    services = _make_services(tmp_path)
    generic_bad = "I'm here and ready to help! What would you like to discuss?"

    cases = [
        ("Hello", "how are you"),
        ("How are you?", "great"),
        ("What is AI?", "artificial intelligence"),
        ("What is Python?", "programming language"),
        ("What is RSI?", "relative strength index"),
        ("Explain it with an example", "eurusd"),
        ("What is my trading system status?", "mt5"),
        ("Tell me something interesting", "interesting"),
        ("I did not understand", "simply"),
    ]
    for q, expected_kw in cases:
        res = await svc.handle_query(services, query=q, session_id="vishesh_9", speak=False)
        ans = res["answer"]
        assert ans.startswith("Hi Vishesh!"), f"Missing 'Hi Vishesh!' prefix for {q!r}: {ans!r}"
        assert ans.count("Vishesh") == 1, f"Duplicate Vishesh greeting for {q!r}: {ans!r}"
        assert generic_bad not in ans, f"Generic fallback leaked for {q!r}: {ans!r}"
        assert expected_kw in ans.lower(), f"Expected {expected_kw!r} in answer for {q!r}: {ans!r}"


@pytest.mark.asyncio
async def test_moti_live_quote_unsupported_symbol_stale_and_scanner(tmp_path: Path) -> None:
    svc = VoiceIntelligenceService()
    services = _make_services(tmp_path)
    from types import SimpleNamespace
    from datetime import UTC, datetime

    now_epoch = int(datetime.now(UTC).timestamp())
    services.mt5.symbol_select = lambda sym, enable=True: True
    services.mt5.symbol_info = lambda sym: SimpleNamespace(digits=5, point=0.00001, spread=12) if sym in ("EURUSD", "XAUUSD") else None
    services.mt5.symbol_info_tick = lambda sym: SimpleNamespace(bid=1.08500, ask=1.08512, last=1.08506, time=now_epoch - 5) if sym == "EURUSD" else None
    services.chart_ta = SimpleNamespace(
        get_candles=lambda sym, tf, count=120: [SimpleNamespace(timestamp_utc="2026-12-20T04:00:00Z") for _ in range(35)],
        compute_indicators=lambda candles, names: {"indicators": [{"name": "RSI_14", "value": 54.2}]},
        understand_chart=lambda sym, tf, candles: SimpleNamespace(overall_bias="BULLISH", regime="TRENDING"),
    )
    services.scanner = SimpleNamespace(
        get_overview=lambda: SimpleNamespace(batch_number=1, unique_scanned_count=20, total_discovered=100),
    )

    q_eur = await svc.handle_query(services, query="What is EURUSD price?", session_id="live_q_1", speak=False)
    assert q_eur["intent"] == "LIVE_QUOTE"
    assert "1.08500" in q_eur["answer"]
    assert "1.08512" in q_eur["answer"]
    assert "scan EURUSD" in q_eur["answer"]

    # Agree to scan EURUSD -> runs analysis, never places a trade
    q_scan = await svc.handle_query(services, query="Yes, scan it", session_id="live_q_1", speak=False)
    assert q_scan["intent"] in ("ANALYSIS", "ANALYSIS_UNAVAILABLE")

    # Misspelled symbol EROUSD -> asks did you mean EURUSD, never silently swaps
    q_typo = await svc.handle_query(services, query="What is EROUSD price?", session_id="live_q_2", speak=False)
    assert q_typo["intent"] == "SYMBOL_CLARIFICATION"
    assert "EURUSD" in q_typo["answer"]

    # Unsupported symbol XYZ123
    q_unk = await svc.handle_query(services, query="Analyse XYZ123", session_id="live_q_2", speak=False)
    assert q_unk["intent"] == "SYMBOL_UNSUPPORTED"

    # Stale quote (> 300s old)
    services.mt5.symbol_info_tick = lambda sym: SimpleNamespace(bid=1.08500, ask=1.08512, last=1.08506, time=now_epoch - 900)
    q_stale = await svc.handle_query(services, query="What is EURUSD price?", session_id="live_q_3", speak=False)
    assert q_stale["intent"] == "LIVE_QUOTE"
    assert "closed or no fresh tick" in q_stale["answer"].lower()

    # Scanner status & why stopped
    q_sc = await svc.handle_query(services, query="Why is the scanner stopped?", session_id="live_q_3", speak=False)
    assert q_sc["intent"] == "SCANNER_STATUS"
    assert "Hi Vishesh!" in q_sc["answer"]


def test_speech_content_filter_and_relevance_validation() -> None:
    from app.voice.knowledge_engine import RetrievedChunk, UniversalKnowledgeEngine
    from app.voice.speech_queue import SpeechContentFilter, SpeechPriority

    # 1. Dashboard UI labels, raw JSON, and debug metadata must be blocked from TTS
    for bad in ("Current Market", "MULTI-MARKET", "Market Regime", '{"ok": true}', "chunk_id=c12 EURUSD"):
        ok, _ = SpeechContentFilter.is_allowed(
            raw_text=bad,
            channel="SYSTEM_NARRATION",
            event_type="UI_UPDATE",
            priority=SpeechPriority.HIGH,
        )
        assert ok is False, f"Expected SpeechContentFilter to block {bad!r}"

    # 2. User conversation answers are allowed
    ok_u, _ = SpeechContentFilter.is_allowed(
        raw_text="Hi Vishesh! EURUSD is currently at 1.08500.",
        channel="USER_CONVERSATION",
        event_type="VOICE_QA_COMPLETED",
        priority=SpeechPriority.HIGH,
    )
    assert ok_u is True

    # 3. Unrelated Wikipedia/Wikidata results must be rejected
    bad_chunk = RetrievedChunk(
        doc_id="w1",
        title="Sheep in the Big City",
        snippet="Sheep in the Big City is an American animated television series.",
        category="General Knowledge",
        source_type="wikipedia",
        score=3.5,
    )
    assert UniversalKnowledgeEngine._is_relevant_chunk("What is artificial intelligence?", bad_chunk) is False

    bad_hughes = RetrievedChunk(
        doc_id="w2",
        title="Howard Hughes",
        snippet="Howard Robard Hughes Jr. was an American business magnate and aviator.",
        category="General Knowledge",
        source_type="wikipedia",
        score=3.5,
    )
    assert UniversalKnowledgeEngine._is_relevant_chunk("What is RSI?", bad_hughes) is False
    assert UniversalKnowledgeEngine._is_relevant_chunk("Who was Howard Hughes?", bad_hughes) is True

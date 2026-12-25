"""Tests for MOTI Wake-Word ('Hey Moti'), State Machine, Mute/Interrupt, and M01-M24 Q&A."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.voice.intelligence import VoiceIntelligenceService
from app.voice.moti_listener import MotiListenerService, MotiState, match_hey_moti
from app.voice.speech_queue import SmartSpeechQueue, SpeechPriority


def test_hey_moti_wake_phrase_matching():
    ok1, rem1 = match_hey_moti("Hey Moti")
    assert ok1 is True and rem1 == ""

    ok2, rem2 = match_hey_moti("Hey Moti, aaj market mein kya chal raha hai?")
    assert ok2 is True and "aaj market" in rem2

    ok3, _ = match_hey_moti("EURUSD chart looks bullish")
    assert ok3 is False

    ok4, _ = match_hey_moti("Hey, Maudi.")
    assert ok4 is True


def test_moti_state_machine_mute_interrupt_and_followup(tmp_path):
    from tests.test_voice_intelligence import _make_voice_services

    svc, _ = _make_voice_services(tmp_path, connected=True, multi_btc=True)
    moti = MotiListenerService()
    moti.attach_services(svc)
    moti.enabled = True
    moti.state = MotiState.WAITING_FOR_WAKE_WORD

    # 1. Say "Hey Moti" -> responds "Yes, bataiye. Main sun raha hoon." and enters LISTENING
    r1 = moti.handle_transcript_input("Hey Moti")
    assert r1["wake_detected"] is True
    assert r1["answer"] == "Yes, bataiye. Main sun raha hoon."
    assert moti.state == MotiState.LISTENING

    # 2. Ask follow-up question while LISTENING -> enters SPEAKING until browser playback_completed()
    r2 = moti.handle_transcript_input("BTCUSD wali trade check karo")
    assert r2["query_result"]["intent"] == "POSITIONS_CLARIFY"
    assert r2["query_result"]["data"]["clarification_needed"] is True
    assert moti.state == MotiState.SPEAKING
    moti.playback_completed()
    assert moti.state == MotiState.WAITING_FOR_WAKE_WORD

    # 3. Mute ignores input; unmute restores listening
    moti.mute()
    assert moti.state == MotiState.MUTED
    r_muted = moti.handle_transcript_input("Hey Moti")
    assert r_muted.get("ignored") is True
    moti.unmute()
    assert moti.state == MotiState.WAITING_FOR_WAKE_WORD

    # 4. Interrupt transitions to LISTENING
    moti.interrupt()
    assert moti.state == MotiState.LISTENING


@pytest.mark.asyncio
async def test_moti_m18_fundmanager_and_agents_queries(tmp_path):
    from tests.test_voice_intelligence import _make_voice_services

    svc, _ = _make_voice_services(tmp_path)
    svc.execution.risk_engine.rejections = [SimpleNamespace(reason="Daily loss cap reached")]
    svc.fund_manager = SimpleNamespace(
        get_overview=lambda: SimpleNamespace(
            state="COOLDOWN",
            operating_mode="AUTONOMOUS_DEMO",
            auto_enabled=True,
            cycles_completed=5,
            signals_generated=12,
            signals_rejected=12,
        )
    )
    svc.opportunities = SimpleNamespace(
        latest_scan=SimpleNamespace(
            best_opportunity=SimpleNamespace(
                symbol="EURUSD",
                direction="SELL",
                score=81.2,
                ai_specialists_summary={"agents_count": 15, "regime": "STRONG_DOWNTREND"},
            )
        )
    )

    vi = VoiceIntelligenceService()
    r_m18 = await vi.handle_query(svc, query="M18 ne last trade reject kyu ki?", speak=False)
    assert r_m18["intent"] == "M18_REJECTIONS"
    assert "Daily loss cap reached" in r_m18["answer"]

    r_fm = await vi.handle_query(svc, query="FundManager abhi kya kar raha hai?", speak=False)
    assert r_fm["intent"] == "FUND_MANAGER"
    assert "COOLDOWN" in r_fm["answer"]

    r_ag = await vi.handle_query(svc, query="AI agents ne kya conclusion nikala?", speak=False)
    assert r_ag["intent"] == "AI_AGENTS"
    assert "15 agents" in r_ag["answer"]


def test_speech_queue_deduplication_and_playback_ack():
    q = SmartSpeechQueue()
    a1 = q.enqueue(
        event_id="ev-dedup-1",
        event_type="TEST",
        category="CAT",
        priority=SpeechPriority.HIGH,
        raw_text="Test 1",
        cooldown_sec=0.0,
    )
    a2 = q.enqueue(
        event_id="ev-dedup-1",
        event_type="TEST",
        category="CAT",
        priority=SpeechPriority.HIGH,
        raw_text="Test 1",
        cooldown_sec=0.0,
    )
    assert a1 is not None and a2 is None
    q.acknowledge("ev-dedup-1", "PLAYED", tts_status="SUCCESS", delivery_status="DELIVERED", playback_status="PLAYED")
    assert q.get_history()[0]["playback_status"] == "PLAYED"


def test_moti_acoustic_pcm_vad_and_faster_whisper(tmp_path):
    import io
    import numpy as np
    import soundfile as sf
    from tests.test_voice_intelligence import _make_voice_services
    from app.voice.tts_engine import CentralTTSEngine

    tts = CentralTTSEngine()
    wav_bytes, _ = tts._synth_piper_sync("Hey Moti", "ENGLISH", None, 1.0)
    assert wav_bytes and len(wav_bytes) > 1000

    pcm, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32")
    if pcm.ndim > 1:
        pcm = pcm.mean(axis=1)
    if sr != 16000 and len(pcm) > 0:
        x_old = np.linspace(0.0, 1.0, len(pcm), endpoint=False)
        x_new = np.linspace(0.0, 1.0, max(1, int(len(pcm) * 16000 / sr)), endpoint=False)
        pcm = np.interp(x_new, x_old, pcm).astype(np.float32)

    svc, _ = _make_voice_services(tmp_path, connected=True)
    moti = MotiListenerService()
    moti.attach_services(svc)
    moti.enabled = True
    moti.audio_source = "BROWSER_WS"
    moti.mic_connected = True
    moti.state = MotiState.WAITING_FOR_WAKE_WORD

    # Feed speech frames + 0.9s trailing silence to trigger VAD + faster-whisper STT
    events = []
    chunk_size = 4096
    for i in range(0, len(pcm), chunk_size):
        res = moti.ingest_pcm_frame(pcm[i : i + chunk_size], sample_rate=16000)
        if res is not None:
            events.append(res)
    silence = np.zeros(4096, dtype=np.float32)
    for _ in range(10):
        res = moti.ingest_pcm_frame(silence, sample_rate=16000)
        if res is not None:
            events.append(res)

    assert len(events) >= 1
    last_ev = events[-1]
    assert last_ev.get("last_transcript")
    assert moti.frames_received > 0
    assert moti.stt_latency_ms > 0
    assert moti.vad_engine == "silero_vad"
    assert moti.last_speech_prob > 0.0


@pytest.mark.asyncio
async def test_speech_queue_two_channels_dedup_priority_and_m18_polling(tmp_path):
    from tests.test_voice_intelligence import _make_voice_services

    svc, _ = _make_voice_services(tmp_path, connected=True)
    svc.execution.risk_engine.rejections = []
    q = SmartSpeechQueue()

    # First poll initializes without replaying historical state
    q.poll_from_services(svc, language="ENGLISH")
    q.drain_queue()

    # 1. Repeated unchanged M18 polling must NOT generate narration
    p1 = q.poll_from_services(svc, language="ENGLISH")
    assert len(p1) == 0

    # Repeated identical M18 Risk Firewall system narration must be deduplicated
    a1 = q.enqueue(
        event_id="m18-stat-1",
        event_type="RISK_STATUS",
        category="Risk Warnings",
        priority=SpeechPriority.NORMAL,
        raw_text="M18 Risk Firewall is active (25 rules). Emergency kill switch: OFF.",
        channel="SYSTEM_NARRATION",
        cooldown_sec=0.0,
    )
    a2 = q.enqueue(
        event_id="m18-stat-2",
        event_type="RISK_STATUS",
        category="Risk Warnings",
        priority=SpeechPriority.NORMAL,
        raw_text="M18 Risk Firewall is active (25 rules). Emergency kill switch: OFF.",
        channel="SYSTEM_NARRATION",
        cooldown_sec=0.0,
    )
    assert a1 is not None and a2 is None

    # 2. A new M18 rejection is narrated once, then silent on subsequent polls
    svc.execution.risk_engine.rejections.append(SimpleNamespace(symbol="EURUSD", reason="Daily loss limit reached"))
    p2 = q.poll_from_services(svc, language="ENGLISH")
    rej_items = [x for x in p2 if "M18 rejected" in x.raw_text and "Daily loss limit reached" in x.raw_text]
    assert len(rej_items) == 1
    q.acknowledge(rej_items[0].event_id, "PLAYED")
    p3 = q.poll_from_services(svc, language="ENGLISH")
    assert not any("M18 rejected" in x.raw_text for x in p3)

    # 3. LOW system events stay in activity log only (never enter speech queue)
    rec_low = q.record_task(
        task_id="low-heartbeat-1",
        task_type="HEARTBEAT",
        source_module="SYSTEM",
        action_name="Heartbeat",
        speak_text="Routine heartbeat",
        priority=SpeechPriority.LOW,
        channel="SYSTEM_NARRATION",
    )
    assert rec_low.speech_status == "ACTIVITY_LOG_ONLY"
    assert not any(it["raw_text"] == "Routine heartbeat" for it in q.get_queue_snapshot()["items"])

    # 4. Channel separation & priority: CRITICAL > USER_CONVERSATION > HIGH system
    q.enqueue(
        event_id="sys-high-1",
        event_type="SCAN",
        category="Market Scanning",
        priority=SpeechPriority.HIGH,
        raw_text="Scanner finished.",
        channel="SYSTEM_NARRATION",
        cooldown_sec=0.0,
    )
    q.enqueue(
        event_id="user-q-1",
        event_type="VOICE_QA",
        category="VOICE_AI",
        priority=SpeechPriority.HIGH,
        raw_text="Python is a high-level language.",
        channel="USER_CONVERSATION",
        cooldown_sec=0.0,
    )
    q.enqueue(
        event_id="sys-crit-1",
        event_type="MT5_DISC",
        category="MT5 Connection",
        priority=SpeechPriority.CRITICAL,
        raw_text="MetaTrader 5 disconnected.",
        channel="SYSTEM_NARRATION",
        cooldown_sec=0.0,
    )
    ordered = [it["event_id"] for it in q.get_queue_snapshot()["items"]]
    assert ordered.index("sys-crit-1") < ordered.index("user-q-1") < ordered.index("sys-high-1")

    # 5. FastAPI, MT5 positions, and loss analysis queries
    vi = VoiceIntelligenceService()
    r_fa = await vi.handle_query(svc, query="What is FastAPI?", speak=False)
    assert "FastAPI" in r_fa["answer"]
    r_pos = await vi.handle_query(svc, query="Abhi kitni positions open hain?", speak=False)
    assert r_pos["intent"] in ("POSITIONS", "POSITIONS_EMPTY")
    r_loss = await vi.handle_query(svc, query="Recent trading losses batao", speak=False)
    assert r_loss["intent"] == "LOSS_ANALYSIS"


@pytest.mark.asyncio
async def test_general_conversation_corpus_router_and_contextual_memory(tmp_path):
    from app.voice.conversation_corpus import general_conversation_corpus
    from app.voice.intelligence import classify_query
    from tests.test_voice_intelligence import _make_voice_services

    assert len(general_conversation_corpus.entries) > 50
    assert "pytorch_chatbot_intents" in general_conversation_corpus.sources_loaded

    assert classify_query("How are you?") == "GENERAL_CONVERSATION"
    assert classify_query("Hello Moti") == "GREETING"
    assert classify_query("What is FastAPI?") == "TECHNICAL_QUESTION"
    assert classify_query("What is quantum computing?") in ("GENERAL_KNOWLEDGE", "TECHNICAL_QUESTION")
    assert classify_query("Explain photosynthesis.") == "GENERAL_KNOWLEDGE"
    assert classify_query("Explain my trading architecture.") == "SYSTEM_STATUS"
    assert classify_query("What is my current profit?") == "MT5_ACCOUNT_QUERY"
    assert classify_query("Why did M18 reject my trade?") == "TRADING_QUERY"
    assert classify_query("Start autonomous mode.") == "SYSTEM_COMMAND"
    assert classify_query("Curren") == "UNKNOWN_QUERY"

    svc, _ = _make_voice_services(tmp_path, connected=True)
    vi = VoiceIntelligenceService()

    r_cur = await vi.handle_query(svc, query="Curren", session_id="ctx-1", speak=False)
    assert r_cur["intent"] == "CLARIFICATION_NEEDED"
    assert "Toyota" not in r_cur["answer"]

    moti = MotiListenerService()
    moti.attach_services(svc)
    moti.enabled = True
    moti.state = MotiState.LISTENING
    r_hall = moti.handle_transcript_input("Thank you for watching.")
    assert r_hall.get("ignored") is True and r_hall.get("reason") == "HALLUCINATION_FILTERED"

    r_hi = await vi.handle_query(svc, query="How are you?", session_id="ctx-1", speak=False)
    assert "MOTI" in r_hi["answer"] or "ready" in r_hi["answer"].lower() or "good" in r_hi["answer"].lower()

    r_joke = await vi.handle_query(svc, query="Tell me a joke", session_id="ctx-1", speak=False)
    assert len(r_joke["answer"]) > 10

    # Contextual follow-up chain
    r_py = await vi.handle_query(svc, query="What is Python?", session_id="ctx-2", language="ENGLISH", speak=False)
    assert "programming language" in r_py["answer"].lower()
    r_use = await vi.handle_query(svc, query="What is it used for?", session_id="ctx-2", language="ENGLISH", speak=False)
    assert "automation" in r_use["answer"].lower()
    r_auto = await vi.handle_query(svc, query="Explain the first one.", session_id="ctx-2", language="ENGLISH", speak=False)
    assert "repetitive" in r_auto["answer"].lower()

    # Never leak internal metadata
    for ans in (r_hi["answer"], r_joke["answer"], r_py["answer"], r_use["answer"], r_auto["answer"]):
        assert "document_id" not in ans
        assert "COOLDOWN_SKIPPED" not in ans
        assert "QUEUED" not in ans

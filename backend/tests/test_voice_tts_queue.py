"""Tests for Financial Speech Text Normalization, Piper Local TTS, Fallback, and Smart Speech Queue."""

from types import SimpleNamespace

import pytest

from app.voice.normalizer import normalize_for_speech
from app.voice.speech_queue import SmartSpeechQueue, SpeechPriority
from app.voice.tts_engine import CentralTTSEngine, TTSProviderId


def test_financial_speech_normalization() -> None:
    raw = "EURUSD BUY 0.01 lots on M15. Entry 1.07310, SL 1.07100, TP 1.07730. Profit $25.50 (80.00%)."
    spoken = normalize_for_speech(raw, language="HINGLISH")
    assert "Euro US Dollar" in spoken
    assert "Buy" in spoken
    assert "zero point zero one lots" in spoken
    assert "15-minute timeframe" in spoken
    assert "one point zero seven three one zero" in spoken
    assert "Stop Loss" in spoken
    assert "Take Profit" in spoken
    assert "25 dollars and 50 cents" in spoken
    assert "80 percent" in spoken

    crypto = normalize_for_speech("BTCUSDT ETHUSDT SELL H1", language="ENGLISH")
    assert "Bitcoin US Dollar Tether" in crypto
    assert "Ethereum US Dollar Tether" in crypto
    assert "Sell" in crypto
    assert "1-hour timeframe" in crypto

    # Never read raw JSON aloud
    stripped = normalize_for_speech('Trade failed {"error_code": 500}', language="ENGLISH")
    assert "{" not in stripped and "error_code" not in stripped


@pytest.mark.asyncio
async def test_piper_local_tts_and_indic_fallback() -> None:
    engine = CentralTTSEngine()
    status = engine.get_status()
    assert status["providers"]["AI4BHARAT_INDIC_TTS"] == "UNAVAILABLE"
    assert status["providers"]["PIPER_LOCAL"] == "READY"
    assert "hi_IN-priyamvada-medium" in status["piper_models"]
    assert "en_US-amy-medium" in status["piper_models"]
    assert status["default_female_voices"]["HINDI"] == "hi_IN-priyamvada-medium"
    assert status["default_female_voices"]["HINGLISH"] == "en_US-amy-medium"

    # Hinglish synthesis via Piper
    res_hinglish = await engine.synthesize(
        "Namaste, AI trading system ready hai. EURUSD par nayi BUY position execute hui hai.",
        language="HINGLISH",
        provider=TTSProviderId.PIPER_LOCAL.value,
    )
    assert res_hinglish["ok"] is True
    assert res_hinglish["provider"] == "PIPER_LOCAL"
    assert res_hinglish["model"] == "en_US-amy-medium"
    assert res_hinglish["audio_base64"] is not None
    assert len(res_hinglish["amplitudes"]) > 5

    # Hindi Devanagari synthesis via female hi_IN-priyamvada-medium
    res_hi = await engine.synthesize(
        "नमस्ते, एआई ट्रेडिंग सिस्टम तैयार है।",
        language="HINDI",
        provider=TTSProviderId.PIPER_LOCAL.value,
    )
    assert res_hi["ok"] is True
    assert res_hi["model"] == "hi_IN-priyamvada-medium"
    assert res_hi["audio_base64"] is not None

    # Requesting unavailable AI4Bharat Indic-TTS falls back cleanly to Piper Local
    res_fb = await engine.synthesize(
        "Daily loss limit reach ho gayi hai.",
        language="HINGLISH",
        provider=TTSProviderId.AI4BHARAT_INDIC_TTS.value,
    )
    assert res_fb["fallback_used"] is True
    assert res_fb["provider"] == "PIPER_LOCAL"
    assert res_fb["audio_base64"] is not None


def test_smart_speech_queue_dedup_cooldown_and_transitions() -> None:
    q = SmartSpeechQueue()
    # Dedup by event_id
    first = q.enqueue("ev-1", "SCAN", "Market Scanning", SpeechPriority.NORMAL, "Global market scanning started.")
    dup = q.enqueue("ev-1", "SCAN", "Market Scanning", SpeechPriority.NORMAL, "Global market scanning started.")
    assert first is not None
    assert dup is None

    # Critical preempts normal and stays in queue until acknowledged
    crit = q.enqueue("ev-crit", "MT5_DISC", "MT5 Connection", SpeechPriority.CRITICAL, "MetaTrader 5 disconnected.")
    assert crit is not None
    pending = q.get_pending_for_frontend()
    assert len(pending) == 1
    assert pending[0].event_id == "ev-crit"
    assert pending[0].delivery_state == "SENT_TO_FRONTEND"

    # Still pending until acknowledged
    assert len(q.get_pending_for_frontend()) == 1
    assert q.acknowledge("ev-crit", "PLAYED") is True
    assert len(q.get_pending_for_frontend()) == 0

    # First poll reconciles existing open position without announcing as new trade
    existing_pos = SimpleNamespace(position_ticket=101, symbol="EURUSD", direction="BUY", volume=0.01, entry_price=1.08, stop_loss=1.075, take_profit=1.09, status="OPEN")
    services = SimpleNamespace(
        mt5=SimpleNamespace(health_check=lambda: {"status": "connected"}),
        execution=SimpleNamespace(positions={101: existing_pos}, trades=[]),
        fund_manager=SimpleNamespace(state="STOPPED"),
        opportunities=None,
        risk_authority=None,
    )
    startup_items = q.poll_from_services(services, language="HINGLISH")
    assert len(startup_items) == 1
    assert startup_items[0].event_type == "STARTUP"

    # Second poll with no changes emits nothing
    assert q.poll_from_services(services, language="HINGLISH") == []

    # New confirmed position 102 triggers TRADE_EXECUTED announcement
    new_pos = SimpleNamespace(position_ticket=102, symbol="GBPUSD", direction="SELL", volume=0.05, entry_price=1.27450, stop_loss=1.27700, take_profit=1.26950, status="OPEN")
    services.execution.positions[102] = new_pos
    trade_items = q.poll_from_services(services, language="HINGLISH")
    assert len(trade_items) == 1
    assert trade_items[0].event_type == "TRADE_EXECUTED"
    assert "British Pound US Dollar" in trade_items[0].spoken_text
    assert "Sell" in trade_items[0].spoken_text


def test_task_activity_record_replay_and_clear() -> None:
    q = SmartSpeechQueue()
    rec = q.record_task(
        task_id="ta-eurusd-1",
        task_type="CHART_ANALYSIS",
        source_module="M03/M04",
        action_name="Chart TA EURUSD M15",
        symbol="EURUSD",
        timeframe="M15",
        stage="COMPLETED",
        status="COMPLETED",
        result_summary="EURUSD M15 TA complete: 14 indicators, bias BULLISH.",
        speak_text="EURUSD M15 chart analysis complete hai. 14 indicators evaluate hue.",
        speak_text_en="EURUSD M15 chart analysis complete with 14 indicators.",
        priority=SpeechPriority.HIGH,
        cooldown_sec=0.0,
        language="HINGLISH",
    )
    assert rec.task_id == "ta-eurusd-1"
    assert rec.speech_event_id == "task-ta-eurusd-1-completed"
    assert rec.speech_status == "QUEUED"

    tasks = q.get_tasks()
    assert len(tasks) == 1
    assert tasks[0]["source_module"] == "M03/M04"

    pending = q.get_pending_for_frontend()
    assert len(pending) == 1
    assert q.get_tasks()[0]["speech_status"] == "SENT_TO_FRONTEND"

    assert q.acknowledge(rec.speech_event_id, "PLAYED") is True
    assert q.get_tasks()[0]["speech_status"] == "PLAYED"

    replayed = q.replay_event(rec.speech_event_id)
    assert replayed is not None
    assert replayed.event_id.startswith("replay-")

    assert q.clear_tasks() == 1
    assert q.get_tasks() == []

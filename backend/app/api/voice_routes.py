"""FastAPI REST Endpoints for Local AI Voice, Piper TTS, and Smart Speech Queue."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from app.core.container import ServiceContainer, get_services
from app.voice.normalizer import normalize_for_speech
from app.voice.speech_queue import global_speech_queue
from app.voice.tts_engine import CentralTTSEngine, TTSProviderId

router = APIRouter(prefix="/api/v1/voice", tags=["AI Voice"])
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]

_tts_engine = CentralTTSEngine()
_speech_queue = global_speech_queue


class SynthesizeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    language: str = "HINGLISH"
    provider: str = TTSProviderId.PIPER_LOCAL.value
    voice_name: str | None = None
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    normalize: bool = True


@router.get("/status")
async def get_voice_status() -> dict[str, Any]:
    """Return active TTS providers, downloaded Piper models, licenses, and speech history."""
    status = _tts_engine.get_status()
    status["history"] = _speech_queue.get_history()[:30]
    return status


@router.post("/synthesize")
async def synthesize_speech(payload: SynthesizeRequest) -> dict[str, Any]:
    """Synthesize normalized financial speech via local Piper / SAPI with automatic fallback."""
    return await _tts_engine.synthesize(
        text=payload.text,
        language=payload.language,
        provider=payload.provider,
        voice_name=payload.voice_name,
        speed=payload.speed,
        normalize=payload.normalize,
    )


@router.post("/test")
async def test_voice_provider(payload: SynthesizeRequest) -> dict[str, Any]:
    """Verify a TTS provider by synthesizing a real test sample."""
    return await _tts_engine.synthesize(
        text=payload.text,
        language=payload.language,
        provider=payload.provider,
        voice_name=payload.voice_name,
        speed=payload.speed,
        normalize=payload.normalize,
    )


class AckRequest(BaseModel):
    event_id: str
    status: str = "PLAYED"  # PLAYING | PLAYED | SKIPPED | FILTERED | FAILED | CANCELLED
    error: str | None = None
    tts_status: str | None = None
    delivery_status: str | None = None
    playback_status: str | None = None


@router.get("/queue")
async def get_voice_queue() -> dict[str, Any]:
    """Inspect active speech queue items and channels."""
    return _speech_queue.get_queue_snapshot()


@router.get("/events")
async def poll_voice_events(
    services: ServicesDep,
    language: str = Query(default="HINGLISH"),
) -> dict[str, Any]:
    """Poll deduplicated, priority-ordered speech announcements from live backend state."""
    items = _speech_queue.poll_from_services(services, language=language)
    return {
        "count": len(items),
        "announcements": [i.model_dump(mode="json") for i in items],
    }


@router.post("/ack")
async def acknowledge_voice_event(payload: AckRequest) -> dict[str, Any]:
    """Acknowledge actual browser audio playback completion, skip, or failure."""
    ok = _speech_queue.acknowledge(
        payload.event_id,
        payload.status,
        payload.error,
        tts_status=payload.tts_status,
        delivery_status=payload.delivery_status,
        playback_status=payload.playback_status,
    )
    if payload.status.strip().upper() in ("PLAYED", "PLAYBACK_COMPLETED"):
        if payload.event_id.startswith("task-moti-") or payload.event_id.startswith("task-vq-"):
            from app.voice.moti_listener import moti_listener_service

            moti_listener_service.playback_completed()
    return {
        "acknowledged": ok,
        "event_id": payload.event_id,
        "status": payload.status,
        "tts_status": payload.tts_status,
        "delivery_status": payload.delivery_status,
        "playback_status": payload.playback_status,
    }


@router.post("/normalize")
async def preview_normalization(text: str = Query(...), language: str = Query(default="HINGLISH")) -> dict[str, str]:
    """Preview financial text normalization without generating audio."""
    return {
        "raw": text,
        "spoken": normalize_for_speech(text, language=language),
        "language": language,
    }


@router.get("/tasks")
async def list_voice_tasks(limit: int = Query(default=40, ge=1, le=120)) -> dict[str, Any]:
    """Return live AI task activity records paired with their voice announcement state."""
    return {
        "tasks": _speech_queue.get_tasks(limit=limit),
        "history": _speech_queue.get_history()[:30],
    }


class VoiceQueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    session_id: str = "default"
    language: str | None = None
    confirm: bool = False
    speak: bool = True


@router.post("/query")
async def query_voice_intelligence(
    payload: VoiceQueryRequest,
    services: ServicesDep,
) -> dict[str, Any]:
    """Answer natural-language questions or execute permitted voice commands using live data."""
    from app.voice.intelligence import voice_intelligence_service

    return await voice_intelligence_service.handle_query(
        services,
        query=payload.query,
        session_id=payload.session_id,
        language=payload.language,
        confirm=payload.confirm,
        speak=payload.speak,
    )


class MotiControlPayload(BaseModel):
    action: str  # start | stop | mute | unmute | interrupt | playback_done | transcript
    device_index: int | None = None
    language: str = "HINGLISH"
    source: str = "BROWSER_WS"
    transcript: str | None = None
    force_wake: bool = False


@router.get("/moti/status")
async def get_moti_status() -> dict[str, Any]:
    from app.voice.moti_listener import moti_listener_service

    return moti_listener_service.get_status()


@router.get("/moti/devices")
async def list_moti_mic_devices() -> dict[str, Any]:
    from app.voice.moti_listener import moti_listener_service

    return {"devices": moti_listener_service.list_input_devices()}


@router.post("/moti/control")
async def control_moti_listener(payload: MotiControlPayload, services: ServicesDep) -> dict[str, Any]:
    import asyncio
    from app.voice.moti_listener import moti_listener_service

    moti_listener_service.attach_services(services, asyncio.get_running_loop())
    act = payload.action.strip().lower()
    if act == "start":
        return moti_listener_service.start(
            device_index=payload.device_index,
            language=payload.language,
            source=payload.source,
        )
    if act == "stop":
        return moti_listener_service.stop()
    if act == "mute":
        return moti_listener_service.mute()
    if act == "unmute":
        return moti_listener_service.unmute()
    if act == "interrupt":
        return moti_listener_service.interrupt()
    if act == "playback_done":
        return moti_listener_service.playback_completed()
    if act == "transcript" and payload.transcript:
        return await asyncio.to_thread(
            moti_listener_service.handle_transcript_input,
            payload.transcript,
            force_wake=payload.force_wake,
        )
    return moti_listener_service.get_status()


@router.websocket("/moti/ws")
async def moti_audio_websocket(websocket: WebSocket) -> None:
    """Receive 16kHz float32 PCM audio frames from browser getUserMedia -> VAD -> faster-whisper."""
    import asyncio
    import numpy as np
    from app.voice.moti_listener import moti_listener_service

    await websocket.accept()
    services = getattr(websocket.app.state, "services", None)
    if services is not None:
        moti_listener_service.attach_services(services, asyncio.get_running_loop())

    try:
        while True:
            msg = await websocket.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            raw_bytes = msg.get("bytes")
            if raw_bytes:
                pcm = np.frombuffer(raw_bytes, dtype=np.float32)
                res = await asyncio.to_thread(moti_listener_service.ingest_pcm_frame, pcm, 16000)
                if res is not None:
                    await websocket.send_json(res)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass


@router.post("/tasks/clear")
async def clear_voice_tasks() -> dict[str, Any]:
    """Clear the AI Activity & Voice Transcript task log."""
    cleared = _speech_queue.clear_tasks()
    return {"cleared": cleared}


@router.post("/replay/{event_id}")
async def replay_voice_event(event_id: str) -> dict[str, Any]:
    """Re-enqueue a previously spoken announcement or task speech by event_id."""
    ann = _speech_queue.replay_event(event_id)
    return {
        "replayed": ann is not None,
        "announcement": ann.model_dump(mode="json") if ann is not None else None,
    }


class KnowledgeIngestPayload(BaseModel):
    title: str
    content: str
    category: str = "General Knowledge"
    source_type: str = "curated_offline"
    source_url: str | None = None
    license_name: str | None = None


class KnowledgeSearchPayload(BaseModel):
    query: str
    top_k: int = Field(default=4, ge=1, le=10)
    category: str | None = None
    allow_external: bool = True


@router.get("/knowledge/stats")
async def get_voice_knowledge_stats(services: ServicesDep) -> dict[str, Any]:
    from app.voice.intelligence import voice_intelligence_service
    return voice_intelligence_service.get_knowledge(services).stats()


@router.post("/knowledge/ingest")
async def ingest_voice_knowledge(payload: KnowledgeIngestPayload, services: ServicesDep) -> dict[str, Any]:
    from app.voice.intelligence import voice_intelligence_service
    return voice_intelligence_service.get_knowledge(services).ingest_document(
        title=payload.title,
        content=payload.content,
        category=payload.category,
        source_type=payload.source_type,
        source_url=payload.source_url,
        license_name=payload.license_name,
    )


@router.post("/knowledge/search")
async def search_voice_knowledge(payload: KnowledgeSearchPayload, services: ServicesDep) -> dict[str, Any]:
    from app.voice.intelligence import voice_intelligence_service
    kn = voice_intelligence_service.get_knowledge(services)
    local = [c.model_dump() for c in kn.search_local(payload.query, top_k=payload.top_k, category=payload.category)]
    ext = [c.model_dump() for c in await kn.search_external(payload.query)] if payload.allow_external and not local else []
    return {"local_hits": local, "external_hits": ext}


@router.post("/memory/clear")
async def clear_voice_memory(session_id: str | None = None) -> dict[str, Any]:
    from app.voice.intelligence import voice_intelligence_service
    voice_intelligence_service.context.clear(session_id=session_id)
    return {"cleared": True, "session_id": session_id or "ALL"}


class InteractionEventPayload(BaseModel):
    action: str
    stage: str = "BUTTON_CLICKED"  # BUTTON_CLICKED | API_ACCEPTED | BACKEND_COMPLETED
    summary: str
    speak: bool = True


@router.post("/interaction-event")
async def record_ui_interaction_event(payload: InteractionEventPayload) -> dict[str, Any]:
    """Notify MOTI of explicit UI control interactions (distinguishing click vs API vs completion)."""
    from app.voice.speech_queue import SpeechPriority, record_task_event

    ann = None
    if payload.speak:
        ann = record_task_event(
            task_id=f"ui-{payload.action.lower()}-{payload.stage.lower()}",
            task_type="UI_INTERACTION",
            source_module="TERMINAL_UI",
            action_name=payload.action,
            stage=payload.stage,
            status="COMPLETED",
            result_summary=payload.summary,
            speak_text=payload.summary,
            speak_text_en=payload.summary,
            priority=SpeechPriority.HIGH,
            cooldown_sec=2.0,
        )
    return {
        "recorded": True,
        "action": payload.action,
        "stage": payload.stage,
        "queued": bool(ann is not None and ann.speech_status in ("QUEUED", "SENT_TO_FRONTEND")),
        "speech_status": ann.speech_status if ann is not None else "NONE",
    }

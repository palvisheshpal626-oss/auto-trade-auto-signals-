"""MOTI Always-Ready Voice Assistant: Continuous Local Mic, VAD, Wake-Word ('Hey Moti') & State Machine."""

from __future__ import annotations

import asyncio
import os
import re
import threading
import time
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

import numpy as np
import psutil
from loguru import logger

from app.voice.speech_queue import SpeechPriority, global_speech_queue, record_task_event


class MotiState(StrEnum):
    DISABLED = "DISABLED"
    REQUESTING_PERMISSION = "REQUESTING_PERMISSION"
    INITIALIZING = "INITIALIZING"
    WAITING_FOR_WAKE_WORD = "WAITING_FOR_WAKE_WORD"
    WAKE_WORD_DETECTED = "WAKE_WORD_DETECTED"
    LISTENING = "LISTENING"
    PROCESSING = "PROCESSING"
    SPEAKING = "SPEAKING"
    INTERRUPTED = "INTERRUPTED"
    RETURNING_TO_LISTENING = "RETURNING_TO_LISTENING"
    MUTED = "MUTED"
    ERROR = "ERROR"


WAKE_PHRASE_RE = re.compile(
    r"\b(?:hey|hi|ok|okay|hello|he|hay|ey)[\s,]+(?:mot[iy]e*|mott[iy]|mod[iy]|maud[iy]e*|mort[iy]|moth[iy]|moot[iy]|maut[iy]|mut[iy])\b|\bmot[iy]\b",
    re.IGNORECASE,
)

_WHISPER_HALLUCINATIONS = {
    "thank you for watching",
    "thanks for watching",
    "thank you for watching!",
    "thanks for watching!",
    "please subscribe",
    "like and subscribe",
    "see you in the next video",
    "subtitles by",
    "amara.org",
    "you",
    "bye",
    "bye.",
}


def match_hey_moti(transcript: str) -> tuple[bool, str]:
    """Return (detected, trailing_question) for local 'Hey Moti' wake-phrase detection."""
    clean = transcript.strip()
    if not clean:
        return False, ""
    m = WAKE_PHRASE_RE.search(clean)
    if not m:
        return False, ""
    trailing = clean[m.end() :].strip(" ,.?!:-")
    return True, trailing


class MotiListenerService:
    """Persistent local Windows microphone + VAD + faster-whisper 'Hey Moti' listener."""

    def __init__(self) -> None:
        self.state: MotiState = MotiState.DISABLED
        self.enabled: bool = False
        self.muted: bool = False
        self.mic_connected: bool = False
        self.device_index: int | None = None
        self.device_name: str | None = None
        self.language: str = "HINGLISH"

        self.last_transcript: str = ""
        self.last_question: str = ""
        self.last_answer: str = ""
        self.last_sources: list[str] = []
        self.last_event_summary: str = ""
        self.last_error: str | None = None
        self.wake_count: int = 0
        self.recovery_count: int = 0
        self.frames_received: int = 0
        self.last_rms: float = 0.0
        self.last_speech_prob: float = 0.0
        self.vad_engine: str = "silero_vad"
        self.stt_latency_ms: float = 0.0
        self.audio_source: str = "BROWSER_WS"  # BROWSER_WS | LOCAL_SOUNDDEVICE
        self.updated_at_utc: str = datetime.now(UTC).isoformat()

        self._services: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._whisper_model: Any = None
        self._vad_model: Any = None
        self._model_name: str = "tiny"
        self._stream_lock = threading.Lock()
        self._proc = psutil.Process(os.getpid())
        self._ws_audio_buf: list[np.ndarray] = []
        self._ws_speech_active: bool = False
        self._ws_silent_blocks: int = 0
        self._vad_lock = threading.Lock()
        self._echo_guard_until_ts: float = 0.0
        self._followup_window_until: float = 0.0
        self._listening_since_ts: float = 0.0
        self._speaking_since_ts: float = 0.0
        self._last_utterance_norm: str = ""
        self._last_utterance_ts: float = 0.0

    def attach_services(self, services: Any, loop: asyncio.AbstractEventLoop | None = None) -> None:
        self._services = services
        if loop is not None:
            self._loop = loop

    @staticmethod
    def list_input_devices() -> list[dict[str, Any]]:
        try:
            import sounddevice as sd

            devs = sd.query_devices()
            out: list[dict[str, Any]] = []
            for idx, d in enumerate(devs):
                if int(d.get("max_input_channels") or 0) > 0:
                    out.append(
                        {
                            "index": idx,
                            "name": str(d.get("name", f"Device {idx}")),
                            "channels": int(d.get("max_input_channels", 1)),
                            "default_samplerate": float(d.get("default_samplerate", 16000.0)),
                        }
                    )
            return out
        except Exception:
            return []

    def _set_state(self, new_state: MotiState, *, error: str | None = None) -> None:
        self.state = new_state
        now_m = time.monotonic()
        if new_state == MotiState.LISTENING:
            self._listening_since_ts = now_m
        elif new_state == MotiState.SPEAKING:
            self._speaking_since_ts = now_m
        if error is not None:
            self.last_error = error
        elif new_state not in (MotiState.ERROR,):
            self.last_error = None
        self.updated_at_utc = datetime.now(UTC).isoformat()

    def _ensure_whisper(self) -> Any:
        if self._whisper_model is None:
            from faster_whisper import WhisperModel

            self._whisper_model = WhisperModel(self._model_name, device="cpu", compute_type="int8")
        return self._whisper_model

    def _ensure_silero_vad(self) -> Any:
        if self._vad_model is None:
            from silero_vad import load_silero_vad

            self._vad_model = load_silero_vad(onnx=False)
        return self._vad_model

    def _detect_speech(self, pcm_f32: np.ndarray, sample_rate: int, rms: float) -> bool:
        """Detect speech using neural silero-vad (with RMS fallback)."""
        try:
            import torch

            vad = self._ensure_silero_vad()
            win_size = 512 if sample_rate >= 16000 else 256
            max_prob = 0.0
            with torch.no_grad():
                for start in range(0, len(pcm_f32), win_size):
                    seg = pcm_f32[start : start + win_size]
                    if len(seg) < win_size:
                        seg = np.pad(seg, (0, win_size - len(seg)))
                    prob = float(vad(torch.from_numpy(seg), sample_rate).item())
                    if prob > max_prob:
                        max_prob = prob
            self.last_speech_prob = round(max_prob, 4)
            self.vad_engine = "silero_vad"
            return (max_prob >= 0.48 and rms >= 0.004) or rms >= 0.045
        except Exception:
            self.vad_engine = "rms_fallback"
            return rms >= 0.015

    def _transcribe_chunk(self, chunk: np.ndarray) -> str:
        """Transcribe 16kHz float32 audio with confidence & anti-hallucination filtering."""
        t0 = time.perf_counter()
        model = self._ensure_whisper()
        segs, _ = model.transcribe(
            chunk,
            language="en",
            initial_prompt="Hey Moti, MT5, EURUSD, BTCUSD, Ethereum, Python, FastAPI.",
            vad_filter=False,
            beam_size=1,
            no_speech_threshold=0.65,
            log_prob_threshold=-1.2,
        )
        valid_parts: list[str] = []
        for s in segs:
            txt = s.text.strip()
            if not txt:
                continue
            no_sp = float(getattr(s, "no_speech_prob", 0.0) or 0.0)
            avg_lp = float(getattr(s, "avg_logprob", 0.0) or 0.0)
            if no_sp > 0.68 or avg_lp < -1.35:
                continue
            if txt.lower().strip(" .!?,") in _WHISPER_HALLUCINATIONS:
                continue
            valid_parts.append(txt)
        self.stt_latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        try:
            if self._vad_model is not None and hasattr(self._vad_model, "reset_states"):
                self._vad_model.reset_states()
        except Exception:
            pass
        return " ".join(valid_parts).strip()

    def start(self, *, device_index: int | None = None, language: str = "HINGLISH", source: str = "BROWSER_WS") -> dict[str, Any]:
        self.language = (language or "HINGLISH").upper()
        self.audio_source = source
        if device_index is not None:
            self.device_index = device_index
        if self.enabled and (source == "BROWSER_WS" or (self._thread is not None and self._thread.is_alive())):
            if self.muted:
                self._set_state(MotiState.MUTED)
            return self.get_status()

        self.enabled = True
        self.muted = False
        self._stop_event.clear()
        self._set_state(MotiState.INITIALIZING)

        if source == "BROWSER_WS":
            self.mic_connected = True
            self._set_state(MotiState.WAITING_FOR_WAKE_WORD)
            return self.get_status()

        devs = self.list_input_devices()
        if not devs:
            self.mic_connected = False
            self._set_state(MotiState.ERROR, error="No microphone input device detected.")
            return self.get_status()

        if self.device_index is None:
            self.device_index = devs[0]["index"]
            self.device_name = devs[0]["name"]
        else:
            match = next((d for d in devs if d["index"] == self.device_index), devs[0])
            self.device_index = match["index"]
            self.device_name = match["name"]

        self._thread = threading.Thread(target=self._audio_loop, name="moti-wake-listener", daemon=True)
        self._thread.start()
        return self.get_status()

    def stop(self) -> dict[str, Any]:
        self.enabled = False
        self._stop_event.set()
        self.mic_connected = False
        with self._vad_lock:
            self._ws_audio_buf.clear()
            self._ws_speech_active = False
            self._ws_silent_blocks = 0
        self._set_state(MotiState.DISABLED)
        return self.get_status()

    def mute(self) -> dict[str, Any]:
        self.muted = True
        with self._vad_lock:
            self._ws_audio_buf.clear()
            self._ws_speech_active = False
            self._ws_silent_blocks = 0
        if self.enabled:
            self._set_state(MotiState.MUTED)
        return self.get_status()

    def unmute(self) -> dict[str, Any]:
        self.muted = False
        if self.enabled:
            self._set_state(MotiState.WAITING_FOR_WAKE_WORD)
        return self.get_status()

    def interrupt(self) -> dict[str, Any]:
        """Interrupt active speech and return to listening."""
        global_speech_queue.interrupt_playback()
        if self.enabled and not self.muted:
            self._set_state(MotiState.INTERRUPTED)
            self._set_state(MotiState.LISTENING)
        return self.get_status()

    def playback_completed(self) -> dict[str, Any]:
        """Called by browser only after actual HTMLAudioElement playback completes."""
        if not self.enabled:
            return self.get_status()
        self._echo_guard_until_ts = time.monotonic() + 0.8
        self._followup_window_until = time.monotonic() + 12.0
        if self.muted:
            self._set_state(MotiState.MUTED)
        elif self.state in (MotiState.WAKE_WORD_DETECTED, MotiState.LISTENING):
            self._set_state(MotiState.LISTENING)
        else:
            self._set_state(MotiState.RETURNING_TO_LISTENING)
            self._set_state(MotiState.WAITING_FOR_WAKE_WORD)
        return self.get_status()

    def ingest_pcm_frame(self, pcm_f32: np.ndarray, sample_rate: int = 16000) -> dict[str, Any] | None:
        """Ingest 16kHz mono float32 PCM frames from browser WebSocket, run VAD + local STT."""
        if not self.enabled or self.muted or pcm_f32.size == 0:
            return None
        self.mic_connected = True
        self.frames_received += 1
        if self.state == MotiState.SPEAKING or time.monotonic() < self._echo_guard_until_ts:
            return None
        rms = float(np.sqrt(np.mean(pcm_f32 * pcm_f32)))
        self.last_rms = round(rms, 5)

        is_speech = self._detect_speech(pcm_f32, sample_rate, rms)
        silence_blocks_limit = 8
        max_blocks = 80
        chunk: np.ndarray | None = None

        with self._vad_lock:
            if is_speech:
                self._ws_speech_active = True
                self._ws_silent_blocks = 0
                self._ws_audio_buf.append(pcm_f32.copy())
            elif self._ws_speech_active:
                self._ws_silent_blocks += 1
                self._ws_audio_buf.append(pcm_f32.copy())

            if self._ws_speech_active and (
                self._ws_silent_blocks >= silence_blocks_limit or len(self._ws_audio_buf) >= max_blocks
            ):
                chunk = np.concatenate(self._ws_audio_buf) if self._ws_audio_buf else None
                self._ws_audio_buf.clear()
                self._ws_speech_active = False
                self._ws_silent_blocks = 0

        if chunk is not None and len(chunk) >= int(sample_rate * 0.35):
            text = self._transcribe_chunk(chunk)
            if text:
                return self.handle_transcript_input(text)
        return None

    def handle_transcript_input(self, transcript: str, *, force_wake: bool = False) -> dict[str, Any]:
        """Process a transcribed utterance (from local mic or browser STT) through MOTI."""
        if self.muted:
            return {"ignored": True, "reason": "MUTED", **self.get_status()}
        clean = transcript.strip()
        if not clean:
            return self.get_status()
        if clean.lower().strip(" .!?,") in _WHISPER_HALLUCINATIONS:
            return {"ignored": True, "reason": "HALLUCINATION_FILTERED", **self.get_status()}

        now_m = time.monotonic()
        # Recover if LISTENING or SPEAKING timed out without a follow-up / playback ack
        if self.state == MotiState.LISTENING and self._listening_since_ts > 0 and (now_m - self._listening_since_ts) > 15.0:
            self._set_state(MotiState.WAITING_FOR_WAKE_WORD)
        elif self.state == MotiState.SPEAKING and self._speaking_since_ts > 0 and (now_m - self._speaking_since_ts) > 18.0:
            self._set_state(MotiState.WAITING_FOR_WAKE_WORD)

        norm_u = " ".join(clean.lower().split())
        if not force_wake and norm_u == self._last_utterance_norm and (now_m - self._last_utterance_ts) < 2.5:
            return {"ignored": True, "reason": "DUPLICATE_UTTERANCE", **self.get_status()}
        self._last_utterance_norm = norm_u
        self._last_utterance_ts = now_m
        self.last_transcript = clean

        if self.state in (MotiState.WAITING_FOR_WAKE_WORD, MotiState.DISABLED, MotiState.ERROR) or force_wake:
            detected, trailing = match_hey_moti(clean)
            is_followup = (
                now_m < self._followup_window_until
                and bool(
                    re.search(
                        r"^(why\??|how\??|explain\s+more\.?|what\s+happened\??|tell\s+me\s+more.*|what\s+is\s+it\s+used\s+for\??|explain\s+the\s+first\s+one\.?|aur\s+batao\.?|kyu\??|kaise\??|aur\s+\w+.*|\w+\s+ka\s+bhi\s+batao\.?|risk\s+kitna\s+hai\??|pichhli\s+baat.*|example.*)$",
                        clean.lower(),
                    )
                )
            )
            if not detected and not force_wake and not is_followup:
                return {"wake_detected": False, **self.get_status()}
            if is_followup and not detected:
                trailing = clean

            self.wake_count += 1
            self._set_state(MotiState.WAKE_WORD_DETECTED)
            ack_text = "Yes, bataiye. Main sun raha hoon."
            if not trailing:
                self.last_answer = ack_text
                record_task_event(
                    task_id=f"moti-wake-{self.wake_count}-{int(time.time() * 1000)}",
                    task_type="MOTI_WAKE",
                    source_module="MOTI",
                    action_name="Hey Moti Activated",
                    stage="COMPLETED",
                    status="COMPLETED",
                    result_summary=ack_text,
                    speak_text=ack_text,
                    speak_text_en=ack_text,
                    priority=SpeechPriority.HIGH,
                    cooldown_sec=0.0,
                    language=self.language,
                    channel="USER_CONVERSATION",
                )
                self._set_state(MotiState.LISTENING)
                return {"wake_detected": True, "answer": ack_text, **self.get_status()}
            clean = trailing

        # Question processing
        self._set_state(MotiState.PROCESSING)
        self.last_question = clean
        res: dict[str, Any] = {}
        if self._services is not None:
            from app.voice.intelligence import voice_intelligence_service

            if self._loop is not None and self._loop.is_running():
                fut = asyncio.run_coroutine_threadsafe(
                    voice_intelligence_service.handle_query(
                        self._services,
                        query=clean,
                        session_id="moti_continuous",
                        language=self.language,
                        speak=True,
                    ),
                    self._loop,
                )
                res = fut.result(timeout=20.0)
            else:
                res = asyncio.run(
                    voice_intelligence_service.handle_query(
                        self._services,
                        query=clean,
                        session_id="moti_continuous",
                        language=self.language,
                        speak=True,
                    )
                )
        self.last_answer = str(res.get("answer") or "")
        self.last_sources = list(res.get("sources") or [str(res.get("intent") or "SYSTEM")])
        self._set_state(MotiState.SPEAKING)
        return {"wake_detected": True, "query_result": res, **self.get_status()}

    def _audio_loop(self) -> None:
        """Continuous 16kHz mono VAD loop with bounded disconnect recovery."""
        import sounddevice as sd

        sample_rate = 16000
        block_size = 1600  # 100ms chunks
        silence_blocks_limit = 8  # ~0.8s silence ends utterance
        max_utterance_blocks = 80  # 8s cap

        try:
            self._ensure_silero_vad()
            self._ensure_whisper()
        except Exception as exc:
            self._set_state(MotiState.ERROR, error=f"STT/VAD init failed: {str(exc)[:120]}")
            return

        while not self._stop_event.is_set() and self.enabled:
            try:
                audio_buf: list[np.ndarray] = []
                speech_active = False
                silent_blocks = 0

                def _cb(indata: np.ndarray, _frames: int, _t: Any, status: Any) -> None:
                    nonlocal speech_active, silent_blocks
                    if self.muted or self._stop_event.is_set():
                        return
                    mono = indata[:, 0].copy()
                    self.frames_received += 1
                    rms = float(np.sqrt(np.mean(mono * mono)))
                    self.last_rms = round(rms, 5)
                    if self.state == MotiState.SPEAKING or time.monotonic() < self._echo_guard_until_ts:
                        return
                    if self._detect_speech(mono, sample_rate, rms):
                        speech_active = True
                        silent_blocks = 0
                        audio_buf.append(mono)
                    elif speech_active:
                        silent_blocks += 1
                        audio_buf.append(mono)

                with sd.InputStream(
                    samplerate=sample_rate,
                    channels=1,
                    dtype="float32",
                    blocksize=block_size,
                    device=self.device_index,
                    callback=_cb,
                ):
                    self.mic_connected = True
                    if self.state in (MotiState.INITIALIZING, MotiState.ERROR):
                        self._set_state(MotiState.MUTED if self.muted else MotiState.WAITING_FOR_WAKE_WORD)

                    while not self._stop_event.is_set() and self.enabled:
                        time.sleep(0.15)
                        now_m = time.monotonic()
                        if self.state == MotiState.LISTENING and self._listening_since_ts > 0 and (now_m - self._listening_since_ts) > 15.0:
                            self._set_state(MotiState.WAITING_FOR_WAKE_WORD)
                        elif self.state == MotiState.SPEAKING and self._speaking_since_ts > 0 and (now_m - self._speaking_since_ts) > 18.0:
                            self._set_state(MotiState.WAITING_FOR_WAKE_WORD)
                        if self.muted:
                            audio_buf.clear()
                            speech_active = False
                            continue
                        if speech_active and (silent_blocks >= silence_blocks_limit or len(audio_buf) >= max_utterance_blocks):
                            chunk = np.concatenate(audio_buf) if audio_buf else np.array([], dtype=np.float32)
                            audio_buf.clear()
                            speech_active = False
                            silent_blocks = 0
                            if len(chunk) >= sample_rate * 0.4:
                                try:
                                    text = self._transcribe_chunk(chunk)
                                    if text:
                                        self.handle_transcript_input(text)
                                except Exception as exc:
                                    logger.warning("MOTI local STT warning: {}", exc)
            except Exception as exc:
                self.mic_connected = False
                self.recovery_count += 1
                self._set_state(MotiState.ERROR, error=f"Mic stream disconnected: {str(exc)[:120]}")
                time.sleep(3.0)

    def get_status(self) -> dict[str, Any]:
        tasks = global_speech_queue.get_tasks(limit=1)
        last_ev = tasks[0]["result_summary"] if tasks else self.last_event_summary
        try:
            mem_mb = round(self._proc.memory_info().rss / (1024 * 1024), 1)
            cpu_pct = round(float(self._proc.cpu_percent(interval=None)), 1)
        except Exception:
            mem_mb, cpu_pct = 0.0, 0.0

        return {
            "assistant_name": "MOTI",
            "wake_phrase": "Hey Moti",
            "wake_engine": "local_sounddevice_vad_faster_whisper",
            "state": self.state.value,
            "enabled": self.enabled,
            "muted": self.muted,
            "mic_connected": self.mic_connected,
            "device_index": self.device_index,
            "device_name": self.device_name,
            "language": self.language,
            "wake_count": self.wake_count,
            "recovery_count": self.recovery_count,
            "frames_received": self.frames_received,
            "last_rms": self.last_rms,
            "last_speech_prob": self.last_speech_prob,
            "vad_engine": self.vad_engine,
            "stt_latency_ms": self.stt_latency_ms,
            "audio_source": self.audio_source,
            "last_transcript": self.last_transcript,
            "last_question": self.last_question,
            "last_answer": self.last_answer,
            "last_sources": self.last_sources,
            "last_system_event": last_ev,
            "last_error": self.last_error,
            "resources": {"cpu_pct": cpu_pct, "memory_rss_mb": mem_mb},
            "updated_at_utc": self.updated_at_utc,
        }


moti_listener_service = MotiListenerService()

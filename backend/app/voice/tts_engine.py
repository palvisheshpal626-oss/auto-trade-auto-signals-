"""Central Local TTS Provider Engine (Piper GPL-3.0, Windows SAPI, Indic-TTS status)."""

from __future__ import annotations

import asyncio
import base64
import io
import os
import subprocess
import tempfile
import time
import wave
from enum import StrEnum
from pathlib import Path
from typing import Any

import numpy as np
from loguru import logger

from app.voice.normalizer import normalize_for_speech


class TTSProviderId(StrEnum):
    AI4BHARAT_INDIC_TTS = "AI4BHARAT_INDIC_TTS"
    PIPER_LOCAL = "PIPER_LOCAL"
    BROWSER_WEB_SPEECH = "BROWSER_WEB_SPEECH"
    OPTIONAL_NATIVE_WINDOWS_TTS = "OPTIONAL_NATIVE_WINDOWS_TTS"


class TTSProviderStatus(StrEnum):
    READY = "READY"
    LOADING = "LOADING"
    GENERATING = "GENERATING"
    PLAYING = "PLAYING"
    UNAVAILABLE = "UNAVAILABLE"
    ERROR = "ERROR"


class CentralTTSEngine:
    """Manages local offline TTS synthesis with model caching, non-blocking execution, and fallbacks."""

    def __init__(self, models_dir: str | Path | None = None) -> None:
        root = Path(__file__).resolve().parents[3]
        self.models_dir = Path(models_dir) if models_dir else (root / "data" / "tts_models")
        self._piper_voices: dict[str, Any] = {}
        self._piper_available = self._check_piper_import()
        self._provider_status: dict[str, str] = {
            TTSProviderId.AI4BHARAT_INDIC_TTS.value: TTSProviderStatus.UNAVAILABLE.value,
            TTSProviderId.PIPER_LOCAL.value: (
                TTSProviderStatus.READY.value
                if (self._piper_available and self._list_piper_models())
                else TTSProviderStatus.UNAVAILABLE.value
            ),
            TTSProviderId.OPTIONAL_NATIVE_WINDOWS_TTS.value: (
                TTSProviderStatus.READY.value if os.name == "nt" else TTSProviderStatus.UNAVAILABLE.value
            ),
            TTSProviderId.BROWSER_WEB_SPEECH.value: TTSProviderStatus.READY.value,
        }
        self._provider_notes: dict[str, str] = {
            TTSProviderId.AI4BHARAT_INDIC_TTS.value: (
                "Coqui TTS dependency has no Python 3.13 Windows wheel; requires isolated Python 3.9/3.10 worker."
            ),
            TTSProviderId.PIPER_LOCAL.value: (
                f"piper-tts (OHF-Voice/piper1-gpl, GPL-3.0) with {len(self._list_piper_models())} local ONNX voice(s)."
            ),
            TTSProviderId.OPTIONAL_NATIVE_WINDOWS_TTS.value: (
                "Windows System.Speech SAPI fallback (en-US voices; no native hi-IN OS voice installed)."
            ),
            TTSProviderId.BROWSER_WEB_SPEECH.value: "Client-side browser SpeechSynthesis fallback.",
        }
        self._last_error: str | None = None

    @staticmethod
    def _check_piper_import() -> bool:
        try:
            import piper_tts.voice  # noqa: F401
            return True
        except Exception:
            return False

    def _list_piper_models(self) -> list[str]:
        if not self.models_dir.exists():
            return []
        return sorted(p.stem for p in self.models_dir.glob("*.onnx"))

    def _get_piper_voice(self, model_name: str) -> Any:
        if model_name in self._piper_voices:
            return self._piper_voices[model_name]
        model_path = self.models_dir / f"{model_name}.onnx"
        if not model_path.exists():
            raise FileNotFoundError(f"Piper model not found: {model_path}")
        from piper_tts.voice import PiperVoice
        self._provider_status[TTSProviderId.PIPER_LOCAL.value] = TTSProviderStatus.LOADING.value
        voice = PiperVoice.load(str(model_path))
        self._piper_voices[model_name] = voice
        self._provider_status[TTSProviderId.PIPER_LOCAL.value] = TTSProviderStatus.READY.value
        return voice

    def _select_piper_model(
        self, language: str, requested_voice: str | None = None, character: str = "FEMALE_AI_ANDROID"
    ) -> str:
        models = self._list_piper_models()
        if not models:
            raise RuntimeError("No Piper .onnx models downloaded in data/tts_models.")
        if requested_voice and requested_voice in models:
            return requested_voice
        lang = language.upper()
        if lang == "HINDI":
            if character == "FEMALE_AI_ANDROID" and "hi_IN-priyamvada-medium" in models:
                return "hi_IN-priyamvada-medium"
            for m in models:
                if m.startswith("hi_IN"):
                    return m
        # Female English / Roman-script Hinglish default: en_US-amy-medium
        if character == "FEMALE_AI_ANDROID" and "en_US-amy-medium" in models:
            return "en_US-amy-medium"
        for m in models:
            if m.startswith("en_US") or m.startswith("en_GB"):
                return m
        return models[0]

    @staticmethod
    def _validate_wav_bytes(wav_bytes: bytes) -> dict[str, Any]:
        """Validate WAV header, sample rate, channels, non-empty frames, and non-zero duration."""
        if not wav_bytes or len(wav_bytes) < 44:
            raise ValueError("Generated WAV payload is empty or truncated (< 44 bytes).")
        if wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
            raise ValueError("Invalid WAV header (missing RIFF/WAVE signature).")
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            channels = int(wf.getnchannels())
            sr = int(wf.getframerate())
            sampwidth = int(wf.getampwidth() if hasattr(wf, "getampwidth") else wf.getsampwidth())
            n_frames = int(wf.getnframes())
            raw_frames = wf.readframes(n_frames)
        if channels < 1 or sr < 8000 or sampwidth not in (1, 2, 3, 4) or n_frames <= 0:
            raise ValueError(
                f"Invalid WAV stream metadata (channels={channels}, sr={sr}, width={sampwidth}, frames={n_frames})."
            )
        duration_ms = round((n_frames / sr) * 1000.0, 1)
        if duration_ms <= 0.0:
            raise ValueError("Generated WAV has zero audio duration.")
        peak_amp = 0
        if sampwidth == 2 and raw_frames:
            pcm = np.frombuffer(raw_frames, dtype=np.int16)
            peak_amp = int(np.max(np.abs(pcm))) if len(pcm) else 0
            if peak_amp <= 0:
                raise ValueError("Generated WAV contains only silence (peak amplitude 0).")
        return {
            "channels": channels,
            "sample_rate": sr,
            "sample_width": sampwidth,
            "frames": n_frames,
            "duration_ms": duration_ms,
            "peak_amplitude": peak_amp,
        }

    @staticmethod
    def _extract_amplitude_envelope(wav_bytes: bytes, fps: int = 30) -> list[float]:
        """Compute normalized 0..1 RMS amplitude envelope from WAV PCM for low-latency robot lip-sync."""
        try:
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                sr = wf.getframerate()
                n_frames = wf.getnframes()
                raw = wf.readframes(n_frames)
                sampwidth = wf.getsampwidth()
            if sampwidth != 2 or not raw:
                return []
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            step = max(1, sr // fps)
            env: list[float] = []
            for i in range(0, len(samples), step):
                chunk = samples[i : i + step]
                rms = float(np.sqrt(np.mean(chunk * chunk))) if len(chunk) else 0.0
                env.append(round(min(1.0, rms * 4.5), 3))
            return env
        except Exception:
            return []

    def _synth_piper_sync(self, spoken_text: str, language: str, voice_name: str | None, speed: float) -> tuple[bytes, str]:
        model = self._select_piper_model(language, voice_name)
        voice = self._get_piper_voice(model)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            try:
                from piper_tts.config import SynthesisConfig
                syn_cfg = SynthesisConfig(length_scale=max(0.5, min(2.0, 1.0 / max(speed, 0.4))))
                voice.synthesize_wav(spoken_text, wf, syn_config=syn_cfg)
            except Exception:
                voice.synthesize_wav(spoken_text, wf)
        return buf.getvalue(), model

    def _synth_windows_sapi_sync(self, spoken_text: str, speed: float) -> tuple[bytes, str]:
        if os.name != "nt":
            raise RuntimeError("Windows SAPI TTS is only supported on Windows.")
        rate = max(-10, min(10, int(round((speed - 1.0) * 5))))
        safe_txt = spoken_text.replace("'", "''")
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = tf.name
        try:
            ps = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.Rate = {rate}; "
                f"$s.SetOutputToWaveFile('{wav_path}'); "
                f"$s.Speak('{safe_txt}'); "
                "$s.Dispose()"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, timeout=20)
            data = Path(wav_path).read_bytes()
            return data, "Windows SAPI (en-US)"
        finally:
            try:
                Path(wav_path).unlink(missing_ok=True)
            except Exception:
                pass

    async def synthesize(
        self,
        text: str,
        language: str = "HINGLISH",
        provider: str = TTSProviderId.PIPER_LOCAL.value,
        voice_name: str | None = None,
        speed: float = 1.0,
        normalize: bool = True,
    ) -> dict[str, Any]:
        """Synthesize speech audio asynchronously with automatic fallback."""
        spoken_text = normalize_for_speech(text, language=language) if normalize else text
        t0 = time.perf_counter()
        used_provider = provider
        fallback_used = False
        fallback_reason: str | None = None
        wav_bytes = b""
        model_used = ""

        if provider == TTSProviderId.BROWSER_WEB_SPEECH.value:
            return {
                "ok": True,
                "provider": TTSProviderId.BROWSER_WEB_SPEECH.value,
                "fallback_used": False,
                "spoken_text": spoken_text,
                "audio_base64": None,
                "amplitudes": [],
                "latency_ms": 0.0,
            }

        try:
            if provider == TTSProviderId.AI4BHARAT_INDIC_TTS.value:
                raise RuntimeError(self._provider_notes[TTSProviderId.AI4BHARAT_INDIC_TTS.value])

            if provider == TTSProviderId.PIPER_LOCAL.value:
                self._provider_status[TTSProviderId.PIPER_LOCAL.value] = TTSProviderStatus.GENERATING.value
                wav_bytes, model_used = await asyncio.to_thread(
                    self._synth_piper_sync, spoken_text, language, voice_name, speed
                )
                self._provider_status[TTSProviderId.PIPER_LOCAL.value] = TTSProviderStatus.READY.value
            elif provider == TTSProviderId.OPTIONAL_NATIVE_WINDOWS_TTS.value:
                wav_bytes, model_used = await asyncio.to_thread(
                    self._synth_windows_sapi_sync, spoken_text, speed
                )
            else:
                raise RuntimeError(f"Unsupported provider: {provider}")
        except Exception as exc:
            self._last_error = str(exc)
            fallback_used = True
            fallback_reason = str(exc)
            logger.warning("TTS provider {} failed ({}); falling back.", provider, exc)
            # Try Piper if failed provider wasn't Piper, else Windows SAPI, else Browser Web Speech
            try:
                if provider != TTSProviderId.PIPER_LOCAL.value and self._piper_available and self._list_piper_models():
                    used_provider = TTSProviderId.PIPER_LOCAL.value
                    wav_bytes, model_used = await asyncio.to_thread(
                        self._synth_piper_sync, spoken_text, language, voice_name, speed
                    )
                elif os.name == "nt" and provider != TTSProviderId.OPTIONAL_NATIVE_WINDOWS_TTS.value:
                    used_provider = TTSProviderId.OPTIONAL_NATIVE_WINDOWS_TTS.value
                    wav_bytes, model_used = await asyncio.to_thread(
                        self._synth_windows_sapi_sync, spoken_text, speed
                    )
                else:
                    used_provider = TTSProviderId.BROWSER_WEB_SPEECH.value
            except Exception as exc2:
                used_provider = TTSProviderId.BROWSER_WEB_SPEECH.value
                fallback_reason = f"{exc} | fallback: {exc2}"

        wav_meta: dict[str, Any] | None = None
        if wav_bytes:
            wav_meta = self._validate_wav_bytes(wav_bytes)
        amplitudes = self._extract_amplitude_envelope(wav_bytes) if wav_bytes else []
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        return {
            "ok": True,
            "provider": used_provider,
            "requested_provider": provider,
            "fallback_used": fallback_used,
            "fallback_reason": fallback_reason,
            "model": model_used,
            "spoken_text": spoken_text,
            "audio_base64": base64.b64encode(wav_bytes).decode("ascii") if wav_bytes else None,
            "mime_type": "audio/wav" if wav_bytes else None,
            "wav_meta": wav_meta,
            "duration_ms": wav_meta["duration_ms"] if wav_meta else 0.0,
            "amplitudes": amplitudes,
            "latency_ms": latency_ms,
        }

    def get_status(self) -> dict[str, Any]:
        return {
            "providers": self._provider_status,
            "notes": self._provider_notes,
            "piper_models": self._list_piper_models(),
            "default_female_voices": {
                "HINDI": "hi_IN-priyamvada-medium",
                "HINGLISH": "en_US-amy-medium",
                "ENGLISH": "en_US-amy-medium",
            },
            "loaded_models": sorted(self._piper_voices.keys()),
            "last_error": self._last_error,
            "licenses": {
                "piper_tts": "GPL-3.0 (OHF-Voice/piper1-gpl)",
                "piper_voices": "MIT / CC0 / Model-specific (rhasspy/piper-voices)",
                "ai4bharat_indic_tts": "MIT (unavailable on Python 3.13 Windows)",
                "windows_sapi": "OS-native Windows System.Speech",
            },
        }

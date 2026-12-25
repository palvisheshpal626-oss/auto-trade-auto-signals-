# MOTI Voice Output Root Cause & Fix Report

**Date:** 2026-12-19  
**Project:** `E:\AI tool for tr`  
**Scope:** End-to-end MOTI Voice Assistant audio output (`User Message -> MOTI Response -> Clean Text -> TTS -> Transport -> Frontend Playback -> Completion`)

---

## 1. Confirmed Root Causes

1. **Frontend Event Polling Gated on `voiceUnlocked` (`frontend/src/lib/preferences.tsx`):**
   - The `/api/v1/voice/events` poller returned early whenever `voiceUnlocked` was `false`.
   - Hands-free `"Hey Moti"` wake-word queries or background task announcements generated without a prior `pointerdown`/`keydown` gesture never polled `/api/v1/voice/events`, leaving queued speech items stuck in `QUEUED` on the backend.

2. **`AudioContext` / `MediaElementAudioSourceNode` Playback Fragility & Missing Fallback (`frontend/src/lib/voiceEngine.ts`):**
   - `playBase64Wav()` previously threw `"AUDIO PLAYBACK BLOCKED — CLICK ENABLE FEMALE AI VOICE"` whenever `AudioContext.state !== "running"` before even attempting direct `HTMLAudioElement` or `speechSynthesis` fallback.
   - `speak()` explicitly aborted on `"AUDIO PLAYBACK BLOCKED"` without falling back to `BROWSER_WEB_SPEECH`, and `playBase64Wav()` routed `new Audio(blobUrl)` through `createMediaElementSource()`, which can fail or go silent if `AudioContext` routing or `blob:` playback is restricted.
   - Blocked events were acknowledged/dropped from `spokenEventIdsRef` or not clearly surfaced in the compact Voice Transcript HUD.

3. **Backend `SynthesizeRequest` Length Limit & Unchunked Long Responses (`backend/app/api/voice_routes.py` & `frontend/src/lib/voiceEngine.ts`):**
   - `SynthesizeRequest.text` enforced `max_length=1000`, causing HTTP `422 Unprocessable Entity` on longer MOTI answers.
   - `voiceEngine.ts` did not split long responses into sentence chunks, and `speakWebSpeech()` lacked `speechSynthesis.resume()` and a watchdog timeout—meaning a stalled Chromium `SpeechSynthesisUtterance` could permanently deadlock `speakChain`.

4. **Missing Compact HUD Playback Lifecycle Visibility (`frontend/src/components/FuturisticAIRobot.tsx`):**
   - The compact Voice Transcript HUD only showed `PLAYING` / `READY` / `MUTED` and did not display `SYNTHESIZING`, `AUDIO_READY`, `COMPLETED`, `FALLBACK_ACTIVE`, `PLAYBACK_BLOCKED`, or `ERROR`, nor per-utterance diagnostics (`provider`, `byteCount`, `durationMs`, `playbackStarted`, `playbackCompleted`, `failureReason`).

---

## 2. Implemented Fixes

- **`backend/app/api/voice_routes.py`**
  - Raised `SynthesizeRequest.text` `max_length` from `1000` to `4000`.
- **`frontend/src/lib/voiceEngine.ts`**
  - Added explicit `PlaybackLifecycleState` (`IDLE`, `SYNTHESIZING`, `AUDIO_READY`, `PLAYING`, `COMPLETED`, `FALLBACK_ACTIVE`, `PLAYBACK_BLOCKED`, `ERROR`) and `PlaybackDiagnostics` (`provider`, `byteCount`, `durationMs`, `playbackStarted`, `playbackCompleted`, `failureReason`) to `SpeechState`.
  - Added `splitIntoSpeechChunks(text, 320)` and `stopGeneration` cancellation so long responses synthesize and play cleanly chunk-by-chunk.
  - Replaced `createMediaElementSource(audio)` primary path with `audioCtx.decodeAudioData(bytes.buffer.slice(0))` -> `AudioBufferSourceNode` -> `AnalyserNode` -> `GainNode(volume)` -> `audioCtx.destination`, with direct `HTMLAudioElement` secondary fallback and `BROWSER_WEB_SPEECH` tertiary fallback.
  - Added watchdog timeouts to both WAV playback and `speakWebSpeech()` (plus `speechSynthesis.resume()` if paused) so `speakChain` cannot deadlock.
- **`frontend/src/lib/preferences.tsx`**
  - Removed the `voiceUnlocked` gate from the `/api/v1/voice/events` poller so polling runs whenever `voice.enabled && !voice.muted` (at a `1000ms` interval).
  - Preserved `PLAYBACK_BLOCKED` events in the queue (instead of acknowledging them as terminal `FAILED`) so they replay automatically as soon as audio is unlocked.
- **`frontend/src/components/FuturisticAIRobot.tsx`**
  - Triggered `voiceEngine.unlockAudio()` on `submitVoiceQuery` and `toggleMic`.
  - Displayed live `playbackState` (`data-testid="voice-playback-state"`), an inline `Unlock Audio` banner when `PLAYBACK_BLOCKED`, and playback diagnostics (`Provider`, `Bytes`, `Duration`, `Started`, `Completed`, `Error`) inside the `Diagnostics` toggle.

---

## 3. Verification Results

- **Backend Voice Test Suites (`pytest`):**
  - Ran `tests/test_voice_tts_queue.py`, `tests/test_moti_voice_assistant.py`, `tests/test_moti_natural_conversation.py`, `tests/test_voice_intelligence.py`: **14 passed, 1 warning in 11.69s**.
- **Frontend TypeScript & Production Build:**
  - `npx tsc --noEmit`: **Passed** (exit code `0`).
  - `npm run build` (`next build`): **Passed** (26/26 static pages built cleanly).
- **Live Backend Synthesis & Queue Pipeline (`http://127.0.0.1:8000`):**
  - `GET /api/v1/voice/status`: `PIPER_LOCAL` = `READY`, models = `["en_US-amy-medium", "en_US-lessac-medium", "hi_IN-pratham-medium", "hi_IN-priyamvada-medium"]`.
  - `POST /api/v1/voice/synthesize` (1,216-char long English text): `ok: true`, `provider: "PIPER_LOCAL"`, `model: "en_US-amy-medium"`, `duration_ms: 105012.2`, `audio_base64` length `6,174,780`, `peak_amplitude: 32767`.
  - `POST /api/v1/voice/query` (`"Hey Moti, how are you?"`, `speak=true`) -> `GET /api/v1/voice/events?language=ENGLISH` -> `POST /api/v1/voice/synthesize` -> `POST /api/v1/voice/ack`: returned `"Hey Vishesh! How are you doing today? I'm MOTI, your personal AI assistant. What can I help you with?"`, `event_id: "task-vq-greeting-1797688802544-completed"`, `duration_ms: 8544.9`, `audio_base64` length `502,504`, `peak_amplitude: 32767`, `acknowledged: true`.
- **Frontend HTTP Verification (`http://127.0.0.1:3000`):**
  - `GET /`: `200 OK`
  - `GET /settings`: `200 OK`
- **Limitation Noted:**
  - The browser subagent failed to launch due to a DNS lookup error for the external model endpoint (`lookup daily-cloudcode-pa.googleapis.com: no such host`), and Playwright is not installed in the local workspace (`backend\.venv` / `frontend`). Therefore, live headless DOM/AudioContext playback in Chromium and physical speaker output were not executed in this environment; they should be confirmed manually by clicking `ENABLE FEMALE AI VOICE` and asking MOTI a question in the running app at `http://127.0.0.1:3000`.

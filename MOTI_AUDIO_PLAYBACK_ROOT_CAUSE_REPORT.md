# MOTI Audio Playback Root Cause & Fix Report

**Date:** 2026-12-20  
**Project:** `E:\AI tool for tr`  
**Issue:** MOTI's 3D female robot avatar displayed lip-sync animations and `PLAYING` status while no audible sound came from the speakers.

---

## 1. Root Cause Analysis

1. **Lip-Sync Animated From Precomputed `amplitudes[]` Even When Audio Output Was Silent (`frontend/src/lib/voiceEngine.ts`):**
   - In `playBase64Wav()`, the `tick()` animation loop fell back to precomputed `amplitudes[idx]` whenever `analyser.getByteTimeDomainData()` read silence (`lvl < 0.04`), and `isSpeaking: true` / `PLAYING` was emitted without checking that `AudioContext.state === "running"` and `gain.gain.value > 0` after `src.start(0)`.
   - Consequently, whenever `AudioContext` was suspended, routed via `createMediaElementSource()` to a silent sink, or had zero gain, the avatar's lips still moved smoothly while zero sound reached the speakers.

2. **`AudioContext` Autoplay / `createMediaElementSource` Routing Fragility & Missing Fallback (`frontend/src/lib/voiceEngine.ts`):**
   - `playBase64Wav()` previously threw `"AUDIO PLAYBACK BLOCKED — CLICK ENABLE FEMALE AI VOICE"` whenever `AudioContext` was suspended before attempting direct `HTMLAudioElement` or `BROWSER_WEB_SPEECH` fallback, and `speak()` aborted on that error without falling back.
   - `unlockAudio()` resumed `AudioContext` without playing a 1-sample silent buffer to unlock Chromium's hardware audio pipeline.
   - `speakWebSpeech()` did not wait for `voiceschanged` when `getVoices()` was initially empty, did not call `speechSynthesis.resume()`, and had no start-watchdog (`2500ms`) or completion watchdog—allowing silent stalls or `speakChain` deadlocks.

3. **Event Polling Gated on `voiceUnlocked` (`frontend/src/lib/preferences.tsx`):**
   - `/api/v1/voice/events` polling returned early whenever `voiceUnlocked` was `false`, preventing hands-free `"Hey Moti"` responses and background announcements from reaching the frontend audio player.

4. **Backend Synthesis Length Limit (`backend/app/api/voice_routes.py`):**
   - `SynthesizeRequest.text` enforced `max_length=1000`, causing HTTP `422` errors on longer MOTI answers.

---

## 2. Modified Files

- **`backend/app/api/voice_routes.py`**
  - Raised `SynthesizeRequest.text` `max_length` from `1000` to `4000`.
- **`frontend/src/lib/voiceEngine.ts`**
  - Added `PlaybackLifecycleState` (`IDLE`, `SYNTHESIZING`, `AUDIO_READY`, `PLAYING`, `COMPLETED`, `FALLBACK_ACTIVE`, `PLAYBACK_BLOCKED`, `ERROR`) and full `PlaybackDiagnostics` (`provider`, `synthesisStatus`, `audioGenerated`, `byteCount`, `durationMs`, `playbackStarted`, `playbackCompleted`, `failureReason`, `fallbackStatus`, `lipSyncStatus`).
  - Added `splitIntoSpeechChunks(text, 320)` and `stopGeneration` cancellation.
  - Replaced `createMediaElementSource()` primary path with `audioCtx.decodeAudioData()` -> `AudioBufferSourceNode` -> `AnalyserNode` -> `GainNode(volume)` -> `audioCtx.destination`, with direct `HTMLAudioElement` (`muted = false`, `preload = "auto"`) secondary fallback and `BROWSER_WEB_SPEECH` tertiary fallback.
  - Gated lip-sync amplitude fallback on `this.audioCtx?.state === "running" && gain.gain.value > 0`, checked `audioCtx.state === "running"` after `src.start(0)`, rejected `volume <= 0`, and prevented `"COMPLETED"` from ever being emitted when `playbackStarted` is `false`.
  - Added `voiceschanged` wait (`350ms`), `speechSynthesis.resume()`, and `2500ms` start-watchdog in `speakWebSpeech()`.
  - Played a 1-sample silent buffer in `unlockAudio()` to unlock browser audio hardware.
- **`frontend/src/lib/preferences.tsx`**
  - Removed the `voiceUnlocked` gate from the `/api/v1/voice/events` poller (`1000ms` interval whenever `voice.enabled && !voice.muted`).
  - Preserved `PLAYBACK_BLOCKED` items in the queue for automatic replay once audio is unlocked.
- **`frontend/src/components/FuturisticAIRobot.tsx`**
  - Added `voiceEngine.unlockAudio()` calls in `submitVoiceQuery` and `toggleMic`.
  - Displayed live `playbackState` (`data-testid="voice-playback-state"`), an inline `Unlock Audio` banner for `PLAYBACK_BLOCKED`, and all 11 audio diagnostic fields (`data-testid="voice-audio-diagnostics"`).

---

## 3. Verification & Test Results

- **Backend Voice Pytest Suites (`pytest`):**
  - `tests/test_voice_tts_queue.py`, `tests/test_moti_voice_assistant.py`, `tests/test_moti_natural_conversation.py`, `tests/test_voice_intelligence.py`: **14 passed, 1 warning in 21.88s**.
- **Frontend TypeScript & Production Build:**
  - `npx tsc --noEmit`: **Passed** (exit code `0`).
  - `npm run build` (`next build`): **Passed** (26/26 static pages).
- **Live Backend Audio Generation & Consecutive Conversations (`http://127.0.0.1:8000`):**
  - Query 1 (`"Hey Moti, how are you?"`): returned `"Hey Vishesh! How are you doing today? I'm MOTI, your personal AI assistant. What can I help you with?"`; Piper synthesized `en_US-amy-medium` WAV (`22050 Hz`, `8521.7 ms`, `501,136` base64 chars, `peak_amplitude: 32767`).
  - Query 2 (`"What is the current MT5 connection status?"`): returned `"System healthy. MT5 connected, Autonomous Master STOPPED, Scanner Batch 49 (13087/13087 unique)."`; Piper synthesized `en_US-amy-medium` WAV (`22050 Hz`, `10774.1 ms`, `633,576` base64 chars, `peak_amplitude: 32767`).
- **Browser / Physical Speaker Verification Note:**
  - Automated headless Chromium playback could not be executed in this environment because the browser subagent failed to start (DNS error for `daily-cloudcode-pa.googleapis.com`) and Playwright is not installed in the workspace. Physical speaker output, mute ON/OFF, volume control, and lip-sync timing should be confirmed directly in the running UI at `http://127.0.0.1:3000`.

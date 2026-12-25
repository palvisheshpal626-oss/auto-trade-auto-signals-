# MOTI NATURAL CONVERSATION, ENGLISH-ONLY & INTELLIGENT ROUTING FIX REPORT

**Date:** 2026-12-19 17:54 IST  
**Project Path:** `E:\AI tool for tr`  
**User Name:** `Vishesh`  
**Mandatory Voice & Text Language:** `ENGLISH` (`en_US-amy-medium`)

---

## 1. Root Cause of Incorrect Responses

1. **Hinglish Language Switching:** `_detect_language()` in [intelligence.py](file:///E:/AI%20tool%20for%20tr/backend/app/voice/intelligence.py) defaulted to or switched into `HINGLISH`/`HINDI`, causing Hinglish replies across corpus lookups and trading queries.
2. **Raw Document Metadata & PDF Leakage:** [knowledge_engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/voice/knowledge_engine.py) appended `({combined[1].title}: {combined[1].snippet[:140]})` to deterministic RAG answers and included `User Project Knowledge` (`docs/*.md`) in ordinary general-knowledge searches (e.g. `"What is Python?"` returning `Project Report: ARCHITECTURE`).
3. **Acronym Symbol Collision:** `_detect_symbol()` matched `"RSI"` against the Nasdaq stock ticker `RSI` instead of treating `RSI` as a technical-analysis indicator, routing `"What is RSI?"` to `ANALYSIS` instead of `GENERAL_KNOWLEDGE`.
4. **Mixed Transcript & Diagnostics:** `FuturisticAIRobot.tsx` displayed module tags, `speech_status`, and `action_name` together with user-facing responses.

---

## 2. Changes Implemented

1. **Personal Greeting & Session State ([intelligence.py](file:///E:/AI%20tool%20for%20tr/backend/app/voice/intelligence.py)):**
   - Added `greeted: False` per session in `VoiceContextManager`. On the first greeting of a new session, MOTI responds: `"Hey Vishesh! How are you doing today? I'm MOTI, your personal AI assistant. What can I help you with?"` Subsequent greetings in the same session do not repeat the full introduction.
2. **Mandatory English-Only Enforcement & Sanitization ([intelligence.py](file:///E:/AI%20tool%20for%20tr/backend/app/voice/intelligence.py)):**
   - Enforced `_detect_language(...) -> "ENGLISH"` unconditionally (even for Hindi/Hinglish voice or text inputs).
   - Added `_sanitize_and_validate_english_response()` inside `_finish()` before TTS enqueueing and transcript storage, stripping `document_name=`, `document_id=`, `section_ref=`, `chunk_id=`, `source_id=`, `retrieval_score=`, `metadata=`, `(Project Report: ...)`, and markdown `#/*/\`` characters while preserving valid symbols (`EURUSD`), technical terms (`Python`, `FastAPI`, `RSI`), and numbers.
3. **Intent & Knowledge Routing ([intelligence.py](file:///E:/AI%20tool%20for%20tr/backend/app/voice/intelligence.py), [knowledge_engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/voice/knowledge_engine.py)):**
   - Added `DOCUMENT_SPECIFIC_QUESTION` and `exclude_project_docs=True` for non-document queries so `"How are you?"`, `"What are you doing?"`, `"Kya kar rahi ho?"`, `"Explain artificial intelligence."`, and `"Mujhe Python sikhao."` never retrieve project PDFs/markdowns.
   - Added `RSI`, `SMA`, `EMA`, `ATR`, `MACD`, `VWAP`, `PDF`, `TTS`, `MOTI`, `M18`, `M19` to `_NON_SYMBOL_WORDS` and added contextual follow-up resolution for `"What is RSI?"` → `"How is it calculated?"` → `"What is its use in trading?"`.
   - Moved `citations` into `data["diagnostics"]["citations"]` and removed raw parenthetical chunk dumps from `answer_with_rag()`.
4. **User Transcript vs Developer Diagnostics ([FuturisticAIRobot.tsx](file:///E:/AI%20tool%20for%20tr/frontend/src/components/FuturisticAIRobot.tsx)):**
   - Added a `User Transcript` / `Diagnostics` toggle (defaulting to clean `User Transcript` showing only `MOTI` + the clean spoken English message + Replay, while `Diagnostics` shows `status`, `source_module`, `action_name`, `speech_status`, and `error_reason`). Locked voice label to `en_US-amy-medium`.

---

## 3. Verification Results

- **Backend Test Suite (`pytest`):** **`17 passed, 1 warning in 13.76s`** across `tests/test_moti_natural_conversation.py`, `tests/test_voice_knowledge_engine.py`, `tests/test_moti_voice_assistant.py`, `tests/test_voice_intelligence.py`, and `tests/test_voice_tts_queue.py`.
- **Frontend TypeScript (`npx tsc --noEmit`):** Exited with code `0`.
- **Live Backend & Piper TTS Verification (`http://127.0.0.1:8000`):**
  - `"Hey Moti"` → `GREETING` (`ENGLISH`): `"Hey Vishesh! How are you doing today? I'm MOTI, your personal AI assistant. What can I help you with?"`
  - `"How are you?"` → `GENERAL_CONVERSATION` (`ENGLISH`): `"I'm doing great and ready to help, Vishesh! How are you?"`
  - `"Kya kar rahi ho?"` → `GENERAL_CONVERSATION` (`ENGLISH`): `"I'm here and ready to help you, Vishesh. What would you like to work on?"`
  - `"Explain artificial intelligence."` → `OPEN_ENDED_RAG` (`ENGLISH`): `"Artificial Intelligence (AI) is the simulation of human-like intelligence in machines that learn from data, recognize patterns, reason, and make decisions."`
  - `"Mujhe Python sikhao."` → `CODING_HELP` (`ENGLISH`): `"Absolutely! Let's start learning Python step by step..."`
  - `"What is RSI?"` → `"How is it calculated?"` → `"What is its use in trading?"` → `GENERAL_KNOWLEDGE` → `CONTEXT_FOLLOWUP` → `CONTEXT_FOLLOWUP` (`ENGLISH`).
  - `"Explain M18 Risk Firewall."` → `RISK` (`ENGLISH`): `"M18 Risk Firewall is active (25 rules). Emergency kill switch: OFF. MT5 LIVE is permanently disabled."`
  - `"Has autonomous trading started?"` → `AUTONOMOUS_STATUS_QUERY` (`ENGLISH`).
  - `POST /api/v1/voice/synthesize` (`PIPER_LOCAL`, `en_US-amy-medium`): `200 OK`, `duration_ms: 3471.4`, `latency_ms: 656.9`, `audio_b64_len: 204176`.

---

## 4. Remaining Limitations

- Live microphone acoustic capture in a physical browser tab was not re-run in this headless turn (existing `test_moti_acoustic_pcm_vad_and_faster_whisper` verified PCM/VAD/Whisper offline).

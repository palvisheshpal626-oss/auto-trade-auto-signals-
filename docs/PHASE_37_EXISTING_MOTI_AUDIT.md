# Phase 37 Existing MOTI Audit

**Engine Version:** `cf-moti-assistant-v37.0.0`
**Generated (UTC):** `2026-12-25T13:30:28.685647+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Physical Wake-Word:** **`PENDING_OPERATOR_TEST`** | **Physical Speaker:** **`PENDING_OPERATOR_CONFIRMATION`**
**Final Verdict:** **`TECHNICAL_PASS_PHYSICAL_PENDING`** | **Phase 38:** Not started automatically.


Existing `backend/app/voice/` preserved intact (`conversation_corpus.py`, `intelligence.py`, `knowledge_engine.py`, `moti_listener.py`, `normalizer.py`, `speech_queue.py`, `tts_engine.py`).

| Package | Status |
| :--- | :--- |
| `faster_whisper` | `1.2.1` |
| `openwakeword` | `installed` |
| `piper` | `installed` |
| `sounddevice` | `0.5.6` |
| `sentence_transformers` | `6.3.0` |
| `langgraph` | `installed` |
| `ollama` | `NOT_INSTALLED` |
| `pydantic_ai` | `NOT_INSTALLED` |
| `speechbrain` | `NOT_INSTALLED` |
| `kokoro` | `NOT_INSTALLED` |

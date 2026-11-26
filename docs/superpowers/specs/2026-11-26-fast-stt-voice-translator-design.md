# Design Specification: Ultra-Fast STT & Live Voice-to-Text Translator

**Date:** 2026-11-26  
**Status:** Approved  
**Topic:** Low-Latency Speech-to-Text Optimization & Live Voice Translation (`task="translate"`)

---

## 1. Intent & Context
Users need real-time, low-latency speech transcription and translation during live interviews. When running locally on CPU, heavy models like `large-v3` create multi-second delays (3-6s), causing late question detection and slow answers. Furthermore, when interviewers speak in regional languages or Hindi, candidates need the option for live **voice-to-text translation directly into English**, in addition to standard transcription.

This feature optimizes the speech pipeline to sub-500ms latency and adds native voice-to-text translation (`task="translate"` vs `task="transcribe"`).

---

## 2. Goals & Non-Goals

### Goals
1. **Sub-500ms Transcription Latency on CPU:**
   - Optimize buffering in `TranscriptManager`: partial updates every `0.6s` (down from `1.2s`) and silence finalization in `0.4s` (down from `0.6s`).
   - Default Whisper CPU model to `base` (or `small`) with greedy `beam_size=1` decoding, reducing transcription latency by ~80-90%.
2. **Native Voice-to-Text Translation (`task="translate"`):**
   - Support Whisper's native translation capability: speech in Hindi, Spanish, French, German, etc. is translated directly into clean English text in real time.
   - Toggle seamlessly between **Transcribe** (preserves original spoken language) and **Translate to English** (translates spoken speech into English).
3. **Real-Time Client WebSocket Control:**
   - Allow dynamic switching of `task` (`"transcribe"` vs `"translate"`) in live sessions without reconnecting or dropping audio.
4. **UI Controls:**
   - Header toggle in the live session workspace (`Transcribe` / `Translate -> EN`).
   - Default STT task and recommended CPU model size in Settings (`/settings`).

### Non-Goals
- Replacing local Whisper with cloud-only external dependencies when offline.
- Synthesizing text-to-speech voice output (this is purely speech-to-text and voice-to-text translation).

---

## 3. Component Design

### A. Whisper Provider Optimization (`whisper_provider.py`)
- Add `task: str = "transcribe"` (`"transcribe"` or `"translate"`) parameter to `transcribe_pcm` and `_transcribe_sync`.
- Pass `task=task` to `model.transcribe()`.
- Set `beam_size=1` for partial chunks and fast final chunks to minimize CPU computation.

### B. Transcript Manager Tuning (`transcript_manager.py`)
- Change defaults: `partial_interval_seconds=0.6`, `silence_finalize_seconds=0.4`.
- Add `self.task: str = "transcribe"` and `set_task(task: str)`.
- Pass `task=self.task` into `stt_provider.transcribe_pcm()`.

### C. WebSocket & Settings Integration (`audio_ws.py`, `settings.py`)
- Handle `{"type": "config", "task": "translate" | "transcribe"}` in `audio_ws.py`.
- Add `stt_task: str = Field(default="transcribe")` in `AppSettings` and `SettingsResponse`/`SettingsUpdate`.
- Add additive column migration in `backend/app/database/connection.py`.

### D. Frontend Workspace & Settings UI
- In `frontend/app/session/[id]/page.tsx`: add a pill button toggle between `Transcribe` and `Translate (EN)` next to the language selector.
- In `frontend/app/settings/page.tsx`: add STT Task selector and clear model recommendation badge (`base` / `small` recommended for CPU speed).

---

## 4. Verification Plan
- Unit tests verifying `task="translate"` parameter passing and faster buffer finalization.
- Pytest test suite regression (all 80+ tests pass).
- Next.js production build (`npm run lint`, `npm run build`).
- Live audio test verifying real-time English translation of Hindi speech.

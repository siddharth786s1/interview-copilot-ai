# Ultra-Fast STT & Live Voice-to-Text Translator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Accelerate Speech-to-Text latency by ~80% on CPU and equip the copilot with a built-in real-time voice-to-text translator that translates Hindi and other languages directly into English on the fly using Whisper's native `task="translate"`.

**Architecture:**
- **Whisper Engine Optimization:** Exposes `task: str = "transcribe"` (`transcribe` | `translate`) and applies greedy `beam_size=1` decoding with INT8 quantization for sub-400ms speech inference on CPU.
- **Low-Latency Transcript Manager:** Reduces partial buffering from `1.2s` to `0.6s` and silence finalization from `0.6s` to `0.4s` for instantaneous speech responsiveness.
- **Dynamic STT Task Configuration:** Allows clients to toggle between `transcribe` (original spoken language) and `translate` (translate foreign speech to English) over WebSocket without interruption.
- **Frontend Live Controls:** Adds a one-click `Transcribe / Translate (EN)` switch to the session header and latency-optimized CPU model defaults (`base` / `small`) in Settings.

**Tech Stack:**
- Python 3.14, Faster-Whisper (CTranslate2), FastAPI WebSockets, SQLModel
- Next.js 15, React 19, TypeScript, Tailwind CSS

**Spec:** [docs/superpowers/specs/2026-11-26-fast-stt-voice-translator-design.md](file:///d:/interview-copilot-ai/docs/superpowers/specs/2026-11-26-fast-stt-voice-translator-design.md)

---

## Global Constraints

- Must never drop audio packets during live task/language switching.
- Transcripts must clearly indicate whether a chunk was transcribed or translated.
- Grounding Guard remains strict; answers must never invent resume or technical facts.
- Zero regressions across the 80 existing tests.

---

## Review Focus

1. **`task="translate"` Parameter Propagation:** Spoken Hindi audio with `task="translate"` generates English text output from Whisper.
2. **Real-Time Buffer Finalization:** Silence of 0.4s triggers finalization rather than waiting 0.6s+, cutting word latency.
3. **Mid-Stream Task Toggle:** Switching from `transcribe` to `translate` via WebSocket updates the manager instantly without restarting the socket.
4. **Fallback for Other STT Providers:** Mock/Deepgram providers handle `task` gracefully without crashing.
5. **CPU Model Size Setting:** Settings allows selecting `base` / `small` with a visible performance badge.

---

### Task 1: Faster-Whisper Provider Optimization & Task Parameter

**Files:**
- Modify: `backend/app/services/transcription/base.py`
- Modify: `backend/app/services/transcription/whisper_provider.py`
- Modify: `backend/app/services/transcription/deepgram_provider.py`
- Test: `backend/tests/unit/test_transcript_manager.py`

**Interfaces:**
- Produces: `transcribe_pcm(..., task: str = "transcribe")` in `SpeechToTextProvider` interface.
- Consumes: `task` parameter passed to `model.transcribe(..., task=task, beam_size=1)`.

- [ ] **Step 1: Write failing test in `test_transcript_manager.py` for `task` propagation**

```python
@pytest.mark.asyncio
async def test_stt_provider_receives_task_parameter():
    stt = FakeSTTProvider(["Translated to English"])
    tm = TranscriptManager(session_id="s-task", stt_provider=stt, task="translate")
    assert tm.task == "translate"
    await tm.process_audio_chunk("tab", make_sine_pcm(0.5))
    flushed = await tm.flush("tab")
    assert len(flushed) == 1
    assert stt.calls[0].get("task") == "translate"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONPATH="backend"; python -m pytest backend/tests/unit/test_transcript_manager.py::test_stt_provider_receives_task_parameter -v`  
Expected: FAIL.

- [ ] **Step 3: Update `base.py`, `whisper_provider.py`, and `deepgram_provider.py`**

- In `base.py`: Add `task: str = "transcribe"` to `transcribe_pcm` signature.
- In `whisper_provider.py`: Accept `task: str = "transcribe"` in `transcribe_pcm` and `_transcribe_sync`. Pass `task=task` to `model.transcribe(..., task=task, beam_size=1)`.
- In `deepgram_provider.py`: Accept `task: str = "transcribe"`.

- [ ] **Step 4: Run test to verify it passes**

Run: `$env:PYTHONPATH="backend"; python -m pytest backend/tests/unit/test_transcript_manager.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/transcription/base.py backend/app/services/transcription/whisper_provider.py backend/app/services/transcription/deepgram_provider.py backend/tests/unit/test_transcript_manager.py
git commit -m "feat: add task translate support to STT provider interface and whisper engine"
```

---

### Task 2: Low-Latency Buffer Tuning & STT Task Support in TranscriptManager

**Files:**
- Modify: `backend/app/services/transcription/transcript_manager.py`
- Test: `backend/tests/unit/test_transcript_manager.py`

**Interfaces:**
- Produces:
  - `partial_interval_seconds=0.6` (default)
  - `silence_finalize_seconds=0.4` (default)
  - `task: str = "transcribe"` in `TranscriptManager.__init__`
  - `set_task(self, task: str) -> None` method
  - Passes `task` to `transcribe_pcm`

- [ ] **Step 1: Write failing test for `set_task` and tuned latency defaults**

```python
def test_transcript_manager_tuned_latency_defaults():
    tm = TranscriptManager(session_id="s-tuning", stt_provider=FakeSTTProvider([]))
    assert tm.partial_interval_bytes == int(0.6 * 32000)
    assert tm.silence_finalize_bytes == int(0.4 * 32000)
    assert tm.task == "transcribe"
    tm.set_task("translate")
    assert tm.task == "translate"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONPATH="backend"; python -m pytest backend/tests/unit/test_transcript_manager.py::test_transcript_manager_tuned_latency_defaults -v`  
Expected: FAIL.

- [ ] **Step 3: Implement defaults and `set_task` in `transcript_manager.py`**

- Update `partial_interval_seconds: float = 0.6` and `silence_finalize_seconds: float = 0.4`.
- Add `self.task = task or "transcribe"`.
- Implement `set_task(self, task: str) -> None`.
- Pass `task=self.task` in `self.stt_provider.transcribe_pcm()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `$env:PYTHONPATH="backend"; python -m pytest backend/tests/unit/test_transcript_manager.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/transcription/transcript_manager.py backend/tests/unit/test_transcript_manager.py
git commit -m "perf: tune transcript manager buffering to 0.4s silence and support task switching"
```

---

### Task 3: WebSocket Protocol & AppSettings Configuration

**Files:**
- Modify: `backend/app/models/settings.py`
- Modify: `backend/app/schemas/settings.py`
- Modify: `backend/app/database/connection.py`
- Modify: `backend/app/api/routes/app_settings.py`
- Modify: `backend/app/api/websockets/audio_ws.py`
- Modify: `backend/app/api/websockets/manager.py`
- Test: `backend/tests/integration/test_foundation.py`

**Interfaces:**
- Produces:
  - `stt_task: str` in `AppSettings` (default `"transcribe"`).
  - Handles `{"type": "config", "task": "translate"}` in `audio_ws.py`.
  - Broadcasts `stt_task` in status messages.

- [ ] **Step 1: Write failing test in `test_foundation.py` for `stt_task` settings**

```python
@pytest.mark.asyncio
async def test_settings_stt_task_configuration(client):
    res = await client.get("/api/settings/")
    assert res.status_code == 200
    assert res.json().get("stt_task") == "transcribe"

    update_res = await client.patch("/api/settings/", json={"stt_task": "translate"})
    assert update_res.status_code == 200
    assert update_res.json().get("stt_task") == "translate"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONPATH="backend"; python -m pytest backend/tests/integration/test_foundation.py::test_settings_stt_task_configuration -v`  
Expected: FAIL.

- [ ] **Step 3: Update `settings.py`, `audio_ws.py`, `manager.py`, and `connection.py`**

- In `backend/app/models/settings.py`: add `stt_task: str = Field(default="transcribe")`. Change default `whisper_model_size` to `"base"`.
- In `backend/app/schemas/settings.py`: add `stt_task: str = "transcribe"` and `Optional[str]`.
- In `backend/app/database/connection.py`: add `("stt_task", "VARCHAR NOT NULL DEFAULT 'transcribe'")` to additive migrations.
- In `backend/app/api/routes/app_settings.py`: map `stt_task`.
- In `backend/app/api/websockets/audio_ws.py`: when payload `type == "config"` has `task`, call `tm.set_task(task)` and broadcast updated status.
- In `backend/app/api/websockets/manager.py`: pass `task` when initializing `TranscriptManager`.

- [ ] **Step 4: Run test to verify it passes**

Run: `$env:PYTHONPATH="backend"; python -m pytest backend/tests/integration/test_foundation.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/models/settings.py backend/app/schemas/settings.py backend/app/database/connection.py backend/app/api/routes/app_settings.py backend/app/api/websockets/audio_ws.py backend/app/api/websockets/manager.py backend/tests/integration/test_foundation.py
git commit -m "feat: add stt_task settings and live websocket task config"
```

---

### Task 4: Frontend Live Voice Translator Toggle & Settings UI

**Files:**
- Modify: `frontend/types/index.ts`
- Modify: `frontend/hooks/useSessionWebSocket.ts`
- Modify: `frontend/app/session/[id]/page.tsx`
- Modify: `frontend/app/settings/page.tsx`

**Interfaces:**
- Produces:
  - `stt_task: 'transcribe' | 'translate'` in `AppSettings`.
  - `sendTaskConfig(task: 'transcribe' | 'translate')` in `useSessionWebSocket.ts`.
  - Live toggle button in session header (`Transcribe` vs `Translate -> EN`).
  - STT Mode and Recommended CPU Model badge in `/settings`.

- [ ] **Step 1: Update TypeScript types in `frontend/types/index.ts`**

Add `stt_task?: 'transcribe' | 'translate';` to `AppSettings`.

- [ ] **Step 2: Update `frontend/hooks/useSessionWebSocket.ts`**

- Add `sttTask?: 'transcribe' | 'translate'` in options.
- Add `sendTaskConfig(task: 'transcribe' | 'translate')` callback sending `{"type": "config", "task": task}`.
- Sync `task` on reconnect.

- [ ] **Step 3: Update `frontend/app/session/[id]/page.tsx`**

- Add state `sttTask: 'transcribe' | 'translate'`.
- In header controls, add quick toggle pill:
  - When `transcribe`: shows `Transcribe` (active).
  - When `translate`: shows `Translate -> EN` in emerald with translation indicator badge.

- [ ] **Step 4: Update `frontend/app/settings/page.tsx`**

- Under Speech Recognition (STT), add STT Task selector:
  `<select value={settings.stt_task} ...>`
  `<option value="transcribe">Transcribe (Original Spoken Language)</option>`
  `<option value="translate">Translate to English in Real-Time</option>`
- Add helpful CPU speed guidance badge next to Whisper Model Size:
  `"Recommendation: 'base' or 'small' for ultra-fast <500ms CPU response; 'large-v3' requires dedicated GPU."`

- [ ] **Step 5: Verify with Next.js lint and build**

Run: `cd frontend; npm run lint; if ($?) { npm run build }`  
Expected: 0 ESLint errors, clean build.

- [ ] **Step 6: Commit**

```bash
git add frontend/types/index.ts frontend/hooks/useSessionWebSocket.ts frontend/app/session/[id]/page.tsx frontend/app/settings/page.tsx
git commit -m "feat: add real-time voice translator toggle and fast CPU model presets to UI"
```

---

### Task 5: End-to-End Verification & Performance Benchmarking

**Files:**
- Test: Full backend suite (`pytest backend/tests/ -v`)
- Test: Live session audio & text translation verification

**Interfaces:**
- Runs full suite, measures latency reduction, verifies live WebSocket translation, and pushes to GitHub.

- [ ] **Step 1: Run full pytest suite across all tests**

Run: `$env:PYTHONPATH="backend"; python -m pytest backend/tests/ -v`  
Expected: 100% tests PASS (82+ tests).

- [ ] **Step 2: Start background daemons and benchmark live STT latency**

- Start FastAPI on `:8000` and Next.js on `:3000`.
- Measure latency with `base` model vs previous `large-v3`.

- [ ] **Step 3: Push to GitHub**

```bash
git push origin main
```

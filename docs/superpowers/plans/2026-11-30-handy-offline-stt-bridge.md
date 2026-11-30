# Handy Offline STT Integration & Ingestion Bridge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integrate `cjpais/handy` with Interview Copilot AI by providing a native OpenAI-compatible LLM endpoint (`POST /v1/chat/completions`), a direct ingestion API (`POST /api/transcription/ingest`), and a desktop companion bridge script so completely offline push-to-talk speech feeds into active interview sessions with real-time AI coaching.

**Architecture:**
- **OpenAI-Compatible Ingestion Proxy (`/v1/chat/completions`):** Connects to Handy's built-in post-processing LLM UI across Windows, macOS, and Linux without OS hooks or compilation. Ingests dictated text, attaches it to the active interview session, and echoes it back in standard OpenAI format for instantaneous desktop typing.
- **Direct REST Ingestion API (`/api/transcription/ingest`):** Provides an explicit endpoint for desktop companion scripts, webhooks, or automated tools.
- **Active Session Resolver & Question Engine:** Resolves the current active session in SQLite, persists `TranscriptSegment`, broadcasts to `/ws/session/{id}`, and evaluates speech in `QuestionDetectionEngine` to trigger Gemini answers.
- **Handy Bridge Utility (`desktop_companion/handy_bridge.py`):** Provides a robust `stdin`-to-`stdout` pass-through CLI filter for pipe-based post-processing.
- **UI & Settings:** Adds Handy configuration guides in `/settings` and a live pulsing `Handy STT` badge in `/session/[id]`.

**Architecture Diagram:**

```mermaid
graph TD
    subgraph "Handy Desktop Client (Offline Whisper + Silero VAD)"
        H1[Push-to-Talk Hotkey] --> H2[Local Speech Inference]
        H2 --> H3[Custom LLM Endpoint or Script Hook]
    end

    subgraph "Interview Copilot AI Backend (FastAPI)"
        H3 -->|POST /v1/chat/completions| OP[OpenAI Compat Router]
        H3 -->|POST /api/transcription/ingest| TR[Transcription Ingestion Router]
        OP --> PIPE[Ingestion Pipeline]
        TR --> PIPE
        PIPE --> ASR[Active Session Resolver]
        ASR --> DB[(SQLite DB)]
        PIPE --> WS[WebSocket Manager]
        PIPE --> QD[Question Detection Engine]
        QD --> GEMINI[Gemini Context & Streaming Answers]
    end

    subgraph "Interview Copilot Web UI"
        WS --> UI_TRANS[Live Transcript with Handy Badge]
        GEMINI --> UI_ANS[Real-Time Coaching Answers]
    end
```

**Tech Stack:**
- Python 3.14, FastAPI, SQLModel, Pydantic v2, Pytest
- Next.js 15, React 19, TypeScript, Tailwind CSS, Lucide Icons

**Spec:** [docs/superpowers/specs/2026-11-30-handy-offline-stt-bridge-design.md](file:///d:/interview-copilot-ai/docs/superpowers/specs/2026-11-30-handy-offline-stt-bridge-design.md)

---

## Global Constraints

- Must work 100% offline without requiring internet access or cloud API keys.
- Zero disruption to Handy's native typing/paste mechanism into other desktop apps.
- Must never create ghost sessions in SQLite when dictating outside an active interview.
- Ingested interviewer questions must trigger AI answers; candidate answers must update session context.
- Zero regressions across existing backend tests and frontend builds.

---

## Review Focus

1. **Native Handy Post-Processing Compatibility:** Sending a request to `POST /v1/chat/completions` returns an OpenAI-compliant response while ingesting the transcript.
2. **Auto-Session Resolution:** Omitting `session_id` correctly attaches to the active session, or returns HTTP 404 when no session is active.
3. **Question Detection Trigger:** Text marked with `auto_detect_questions=True` or `source="tab"` triggers question detection and streaming answers.
4. **`handy_bridge.py` Pass-Through:** The bridge script reads from `stdin` and writes the exact text to `stdout`, routing all diagnostics to `stderr`.
5. **Session Header Badge:** UI receives the transcript event with `provider="handy"` and renders the active indicator badge.

---

### Task 1: Direct Transcription Ingestion API (`POST /api/transcription/ingest`)

**Files:**
- Create: `backend/app/schemas/transcription.py`
- Create: `backend/app/api/routes/transcription.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_transcription_ingest.py`

**Interfaces:**
- Produces: `POST /api/transcription/ingest`
- Consumes: `TranscriptionIngestInput`, `ws_manager.broadcast`, `QuestionDetectionEngine.process_segment`

- [ ] **Step 1: Write failing integration test for transcription ingestion**

```python
# backend/tests/integration/test_transcription_ingest.py
import pytest

@pytest.mark.asyncio
async def test_transcription_ingest_with_active_session(client):
    # Create and activate a session
    s_resp = await client.post("/api/sessions/", json={"title": "Handy Test", "type": "technical"})
    assert s_resp.status_code == 201
    session_id = s_resp.json()["id"]
    await client.patch(f"/api/sessions/{session_id}", json={"status": "active"})

    # Ingest speech without explicit session_id (auto-resolves)
    payload = {
        "text": "Explain the difference between TCP and UDP in distributed systems.",
        "source": "tab",
        "speaker_label": "Interviewer",
        "provider": "handy",
        "is_final": True,
    }
    ingest_resp = await client.post("/api/transcription/ingest", json=payload)
    assert ingest_resp.status_code == 200
    body = ingest_resp.json()
    assert body["status"] == "ok"
    assert body["session_id"] == session_id
    assert body["text"] == payload["text"]

    # Verify transcript is persisted
    t_resp = await client.get(f"/api/sessions/{session_id}/transcript")
    assert t_resp.status_code == 200
    segments = t_resp.json()
    assert len(segments) == 1
    assert segments[0]["text"] == payload["text"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONPATH="backend"; python -m pytest backend/tests/integration/test_transcription_ingest.py -v`  
Expected: FAIL (404 Not Found).

- [ ] **Step 3: Implement ingestion schema and route**

Create `backend/app/schemas/transcription.py`:
```python
from typing import Optional
from pydantic import BaseModel, Field

class TranscriptionIngestInput(BaseModel):
    session_id: Optional[str] = Field(default=None)
    text: str = Field(min_length=1, max_length=10000)
    source: str = Field(default="mic")
    speaker_label: Optional[str] = Field(default="Me")
    is_final: bool = Field(default=True)
    language: str = Field(default="en")
    provider: str = Field(default="handy")
    latency_ms: Optional[int] = Field(default=0)
    auto_detect_questions: bool = Field(default=True)

class TranscriptionIngestResponse(BaseModel):
    status: str = "ok"
    session_id: str
    segment_id: str
    text: str
    source: str
    speaker_label: str
```

Implement `backend/app/api/routes/transcription.py`:
- Auto-resolves active session from DB if `session_id` is None.
- Persists `TranscriptSegment` to SQLite.
- Broadcasts `ManagedTranscriptEvent` over `ws_manager`.
- Invokes `q_engine.process_segment` if question condition is met.
- Include router in `backend/app/main.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `$env:PYTHONPATH="backend"; python -m pytest backend/tests/integration/test_transcription_ingest.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/schemas/transcription.py backend/app/api/routes/transcription.py backend/app/main.py backend/tests/integration/test_transcription_ingest.py
git commit -m "feat(api): add offline transcription ingestion endpoint for external STT tools"
```

---

### Task 2: OpenAI-Compatible Custom LLM Endpoint (`POST /v1/chat/completions`)

**Files:**
- Create: `backend/app/schemas/openai_compat.py`
- Create: `backend/app/api/routes/openai_compat.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_openai_compat.py`

**Interfaces:**
- Produces: `POST /v1/chat/completions`
- Consumes: Ingestion pipeline from `backend/app/api/routes/transcription.py`

- [ ] **Step 1: Write failing test for OpenAI completions endpoint**

```python
# backend/tests/integration/test_openai_compat.py
import pytest

@pytest.mark.asyncio
async def test_openai_chat_completions_ingests_and_echoes(client):
    s_resp = await client.post("/api/sessions/", json={"title": "Handy LLM Test", "type": "technical"})
    session_id = s_resp.json()["id"]
    await client.patch(f"/api/sessions/{session_id}", json={"status": "active"})

    handy_payload = {
        "model": "handy-local",
        "messages": [
            {"role": "user", "content": "I have experience leading distributed database migrations."}
        ]
    }
    res = await client.post("/v1/chat/completions", json=handy_payload)
    assert res.status_code == 200
    body = res.json()
    assert body["object"] == "chat.completion"
    assert len(body["choices"]) == 1
    assert body["choices"][0]["message"]["content"] == handy_payload["messages"][0]["content"]

    # Verify session received transcript
    t_resp = await client.get(f"/api/sessions/{session_id}/transcript")
    assert t_resp.status_code == 200
    assert len(t_resp.json()) == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONPATH="backend"; python -m pytest backend/tests/integration/test_openai_compat.py -v`  
Expected: FAIL.

- [ ] **Step 3: Implement OpenAI completion schema and router**

Implement `backend/app/schemas/openai_compat.py` and `backend/app/api/routes/openai_compat.py`:
- Parses user message content.
- Calls internal ingestion service.
- Returns OpenAI formatted JSON response with identical content.
- Mount router in `backend/app/main.py` under `/v1`.

- [ ] **Step 4: Run test to verify it passes**

Run: `$env:PYTHONPATH="backend"; python -m pytest backend/tests/integration/test_openai_compat.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/schemas/openai_compat.py backend/app/api/routes/openai_compat.py backend/app/main.py backend/tests/integration/test_openai_compat.py
git commit -m "feat(api): add OpenAI-compatible completion endpoint for native Handy post-processing"
```

---

### Task 3: Desktop Companion Handy Bridge Script (`desktop_companion/handy_bridge.py`)

**Files:**
- Create: `desktop_companion/handy_bridge.py`
- Modify: `desktop_companion/README.md`
- Test: `backend/tests/unit/test_handy_bridge.py`

**Interfaces:**
- Produces: CLI utility that passes `stdin` directly to `stdout` while posting to `http://127.0.0.1:8000/api/transcription/ingest`.

- [ ] **Step 1: Write unit test for `handy_bridge.py`**

```python
# backend/tests/unit/test_handy_bridge.py
import io
import sys
from unittest.mock import patch
from desktop_companion.handy_bridge import process_bridge_input

def test_handy_bridge_pass_through_stdout():
    input_text = "Testing offline speech pass-through"
    with patch("urllib.request.urlopen") as mock_url:
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        with patch("sys.stdout", stdout_buf), patch("sys.stderr", stderr_buf):
            result = process_bridge_input(input_text, session_id=None, server_url="http://127.0.0.1:8000")
            assert result == input_text
            assert stdout_buf.getvalue() == input_text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONPATH="backend;desktop_companion"; python -m pytest backend/tests/unit/test_handy_bridge.py -v`  
Expected: FAIL.

- [ ] **Step 3: Implement `desktop_companion/handy_bridge.py`**

Create `desktop_companion/handy_bridge.py`:
- Zero external third-party dependencies (uses `urllib.request`).
- Accepts `--text`, `--session-id`, `--server-url`, or reads from `sys.stdin`.
- Always prints original text to `sys.stdout`.
- Prints logs to `sys.stderr`.
- Update `desktop_companion/README.md` with Handy integration guide.

- [ ] **Step 4: Run test to verify it passes**

Run: `$env:PYTHONPATH="backend;desktop_companion"; python -m pytest backend/tests/unit/test_handy_bridge.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add desktop_companion/handy_bridge.py desktop_companion/README.md backend/tests/unit/test_handy_bridge.py
git commit -m "feat(companion): add zero-dependency Handy bridge pass-through script"
```

---

### Task 4: Frontend UI Badge & Settings Integration

**Files:**
- Modify: `frontend/app/settings/page.tsx`
- Modify: `frontend/app/session/[id]/page.tsx`
- Modify: `frontend/hooks/useSessionWebSocket.ts`

**Interfaces:**
- Produces:
  - Handy integration card in `/settings` showing webhook URL & Handy config steps.
  - Active `Handy STT` indicator in `/session/[id]` that pulses on receiving Handy events.

- [ ] **Step 1: Update `/settings` with Handy integration section**

Add card in `frontend/app/settings/page.tsx`:
- Endpoint: `http://127.0.0.1:8000/v1` (for Handy Custom LLM URL).
- Direct Webhook: `http://127.0.0.1:8000/api/transcription/ingest`.
- Step-by-step instructions for Handy users.

- [ ] **Step 2: Update `/session/[id]` with Handy STT active indicator**

In `frontend/app/session/[id]/page.tsx`:
- Track `lastHandyEventTime`.
- If `Date.now() - lastHandyEventTime < 5000`: badge glows `Handy STT (Active)` in emerald.
- Otherwise displays `Handy STT (Ready)` in zinc.

- [ ] **Step 3: Verify frontend with lint and build**

Run: `cd frontend; npm run lint; if ($?) { npm run build }`  
Expected: 0 errors, clean build.

- [ ] **Step 4: Commit**

```bash
git add frontend/app/settings/page.tsx frontend/app/session/[id]/page.tsx frontend/hooks/useSessionWebSocket.ts
git commit -m "feat(ui): add Handy offline STT settings guide and live session indicator badge"
```

---

### Task 5: End-to-End Verification & Git Sync

**Files:**
- Full test suite: `pytest backend/tests/ -v`

- [ ] **Step 1: Run full test suite across all 86+ backend tests**

Run: `$env:PYTHONPATH="backend;desktop_companion"; python -m pytest backend/tests/ -v`  
Expected: 100% tests PASS.

- [ ] **Step 2: Push commits to GitHub**

Run: `git push origin main`

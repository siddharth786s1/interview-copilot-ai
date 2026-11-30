# Handy Offline STT Integration & Ingestion Bridge Design

**Author:** Antigravity  
**Date:** 2026-11-30  
**Status:** Approved Specification  
**Topic:** Integrating `cjpais/handy` offline speech-to-text with Interview Copilot AI  

---

## 1. Intent & Problem Statement

Users need an extensible, private, and completely offline speech-to-text workflow during interviews and mock practice. [cjpais/Handy](https://github.com/cjpais/Handy) is a popular, open-source, cross-platform desktop application (Tauri v2 + Rust) that provides system-wide push-to-talk dictation running local Whisper models and Silero VAD without any cloud dependencies.

Interview Copilot AI already features an offline `faster-whisper` transcription engine and a WASAPI desktop companion. However, candidates who use Handy for global system hotkey dictation (e.g. hold-to-talk in any window or notes app) currently have no bridge to stream their offline transcriptions directly into an active Interview Copilot session.

This design introduces a first-class **Handy Ingestion Bridge & API** in Interview Copilot AI, enabling Handy to send offline-transcribed text directly into the active session in real time, triggering instant context updates and Gemini coaching answers.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **Dual Ingestion Interfaces for Handy Compatibility:**
  1. **OpenAI-Compatible Custom Endpoint (`POST /v1/chat/completions`):** Connects directly to Handy's native post-processing LLM UI setting across Windows, macOS, and Linux without requiring custom build tools or OS-specific shell hooks. Intercepts dictated text, ingests it into Interview Copilot, and echoes it back in standard OpenAI JSON format so Handy immediately types it into the active desktop window without delay.
  2. **Dedicated Ingestion API (`POST /api/transcription/ingest`):** Direct REST endpoint for scripts, webhooks, and desktop companion tools.
- **Auto-Session Routing:** If no `session_id` is supplied in the ingestion payload, automatically attach the transcript to the most recent active interview session (`status == "active"` or `created`).
- **Real-Time WebSocket & Pipeline Broadcast:** Ingested speech must immediately persist to SQLite, broadcast over `/ws/session/{session_id}`, and feed into `QuestionDetectionEngine` and `ContextManager`.
- **Intelligent Question & Answer Triggering:** If `source == "tab"` or `source == "question"` (or if `auto_detect_questions` is enabled), evaluate the text with `QuestionDetectionEngine` to trigger Gemini coaching answers even if browser tab audio is running.
- **Handy Desktop Bridge Script (`desktop_companion/handy_bridge.py`):** Provide a zero-latency `stdin`-to-`stdout` pass-through filter script with all logging sent to `stderr`.
- **Settings & UI Visibility:** Provide a clear "Handy (Offline Desktop Dictation)" section in Settings with copyable endpoints, and a 5-second transient active badge in the session header.

### Non-Goals
- Recompiling or vendoring the entire Tauri/Rust Handy codebase inside Interview Copilot AI.
- Replacing our built-in dual-stream browser STT (which continues running for browser tab interviewer audio).
- Interfering with Handy's native typing/paste mechanism into other desktop apps.

### Anti-Goals
- Adding mandatory cloud dependencies or internet network calls (offline privacy must remain 100% intact).
- Spawning unwanted ghost sessions in SQLite when dictating outside of an active interview.

---

## 3. Approaches Considered

### Approach 1: Handy Ingestion Bridge & Desktop Companion Integration (Selected)
- **Architecture:** Add an OpenAI-compatible completion proxy and HTTP ingestion endpoint in FastAPI, coupled with a helper script `desktop_companion/handy_bridge.py` and configuration guide for Handy's post-processing hooks.
- **Pros:** 
  - Lightweight and zero new compiled dependencies.
  - Works with standard official Handy binaries on Windows, macOS, and Linux out of the box via Handy's built-in custom LLM provider setting.
  - Clean separation: Handy owns global hotkeys and desktop keystrokes; Interview Copilot AI owns context ingestion and AI answers.
- **Cons:** Requires the user to enter `http://127.0.0.1:8000/v1` in Handy settings or run the bridge script.

### Approach 2: Port Handy's Offline Engine Optimizations Directly in Python
- **Architecture:** Replicate Handy's exact runtime dependencies (ONNX/Silero VAD) strictly inside our Python backend without integrating Handy itself.
- **Pros:** Single codebase.
- **Cons:** Does not provide Handy's core desktop value: global system hotkeys, push-to-talk, and external application dictation.

### Approach 3: Full Desktop Bundle (Vendoring Handy)
- **Architecture:** Clone `cjpais/handy` as a Git submodule and maintain a custom fork with custom Rust bindings.
- **Pros:** Packaged as one unified binary installer.
- **Cons:** High build complexity (requires Rust toolchain, Cargo, Node, Tauri CLI v2) and heavy maintenance burden.

---

## 4. Detailed Design & Interface Contracts

```
+-----------------------------------------------------------+
| cjpais/Handy Desktop App (Local Whisper + Silero VAD)     |
| [Global Hotkey Push-to-Talk: Candidate speaks offline]    |
+-----------------------------+-----------------------------+
                              |
                              | Native Post-Processing: Custom LLM URL
                              | http://127.0.0.1:8000/v1/chat/completions
                              v
+-----------------------------------------------------------+
| Interview Copilot AI Backend (FastAPI on localhost:8000)  |
|                                                           |
| POST /v1/chat/completions OR POST /api/transcription/ingest|
|  -> Finds active session (or uses explicit session_id)    |
|  -> Persists TranscriptSegment to SQLite                  |
|  -> Broadcasts ManagedTranscriptEvent to WebSocket        |
|  -> Evaluates QuestionDetectionEngine (answers generated) |
|  -> Updates ContextManager & Session Learner              |
|  -> Echoes text back to Handy for instant desktop typing  |
+-----------------------------+-----------------------------+
                              |
                              v
+-----------------------------------------------------------+
| Interview Copilot Web UI (/session/<id>)                  |
|  -> Live transcript update with [Handy Offline] badge      |
|  -> Real-time question detection & Gemini streaming reply |
+-----------------------------------------------------------+
```

### 4.1 Ingestion Endpoints

#### Endpoint A: Direct Ingestion (`POST /api/transcription/ingest`)
```python
class TranscriptionIngestInput(BaseModel):
    session_id: Optional[str] = Field(default=None, description="Target session UUID. If omitted, uses active session.")
    text: str = Field(min_length=1, max_length=10000, description="Transcribed text from Handy.")
    source: str = Field(default="mic", description="Audio source: 'mic' (Candidate), 'tab' (Interviewer), or 'question'.")
    speaker_label: Optional[str] = Field(default="Me", description="Speaker display label.")
    is_final: bool = Field(default=True, description="Whether the transcription segment is finalized.")
    language: str = Field(default="en", description="Detected or configured spoken language.")
    provider: str = Field(default="handy", description="Origin provider name.")
    latency_ms: Optional[int] = Field(default=0, description="Inference latency in milliseconds.")
    auto_detect_questions: bool = Field(default=True, description="Evaluate for questions & trigger answers even if mic source.")
```

#### Endpoint B: Handy Native Post-Processing LLM Proxy (`POST /v1/chat/completions`)
Matches standard OpenAI chat completions schema.
Extracts user prompt/text from `messages[-1]["content"]`, invokes the ingestion pipeline, and returns:
```json
{
  "id": "chatcmpl-handy-ingest",
  "object": "chat.completion",
  "created": 1700000000,
  "model": "interview-copilot-handy",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "<exact input text>"
      },
      "finish_reason": "stop"
    }
  ]
}
```

### 4.2 Active Session Resolution Rule
1. If `session_id` is supplied: load session from database. If not found, return HTTP 404.
2. If `session_id` is omitted:
   - Search database for session with `status == "active"`, ordered by `updated_at DESC`.
   - If none active, search for session with `status == "created"`, ordered by `created_at DESC`.
   - If no eligible session is found, return HTTP 404 (`"No active interview session found. Please start a session first."`). Never create ghost sessions.

### 4.3 `desktop_companion/handy_bridge.py` Pass-Through Contract
- Reads transcribed text from `sys.stdin` (or `--text` argument).
- Posts payload to `http://127.0.0.1:8000/api/transcription/ingest` with a 1.5s timeout.
- Immediately outputs the unchanged text to `sys.stdout` so external desktop paste mechanisms succeed without disruption.
- Writes all logs and error diagnostics strictly to `sys.stderr`.

### 4.4 UI Badge Lifecycle
- Session header displays `Handy STT` indicator.
- When an event with `provider == "handy"` arrives, badge pulses green for 5 seconds and returns to idle standby.

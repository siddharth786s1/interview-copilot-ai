# Windows WASAPI Loopback Desktop Companion (PoC)

Captures permitted interviewer audio from **Zoom Desktop**, **Microsoft Teams Desktop**, or any Windows desktop audio output using native **Windows WASAPI Loopback** and streams it directly into the existing Interview Copilot AI FastAPI backend (`/ws/audio/{session_id}`).

No existing backend or frontend services are rewritten — open your session at `http://localhost:3000/session/<session_id>` and watch live transcripts, detected questions, and streaming AI answers appear in real time.

## Setup

```powershell
cd desktop_companion
pip install -r requirements.txt
```

## List Windows WASAPI Devices

```powershell
python wasapi_bridge.py --list-devices
```

## Stream Zoom / Teams Audio to an Active Session

1. Create and open a session in the web dashboard (`http://localhost:3000`).
2. Copy the session UUID from the URL (`/session/<SESSION_ID>`).
3. Start the WASAPI bridge:

```powershell
# System audio loopback only (Interviewer voice from Zoom/Teams)
python wasapi_bridge.py --session-id <SESSION_ID>

# Both System Loopback (Interviewer) + Microphone (Your voice)
python wasapi_bridge.py --session-id <SESSION_ID> --mic
```

Press `Ctrl+C` at any time to flush remaining audio and stop capture cleanly.

---

# Handy Offline STT Desktop Companion (`cjpais/Handy`)

[Handy](https://github.com/cjpais/Handy) is a free, open-source, completely offline speech-to-text desktop app running local Whisper and Silero VAD with global hotkeys (push-to-talk / toggle-to-talk).

Interview Copilot AI integrates seamlessly with Handy using two methods:

### Method 1: Handy Custom LLM Hook (Recommended for GUI Users)

In the Handy Desktop Application settings:
1. Open **Settings** -> **Post Processing / LLM Configuration**.
2. Set Provider to **Custom / OpenAI-Compatible**.
3. Set Base URL to:
   ```
   http://127.0.0.1:8000/v1
   ```
4. Whenever you speak using Handy's global push-to-talk shortcut, the speech is automatically ingested into your active Interview Copilot session while immediately typing into your desktop window.

### Method 2: Pass-Through CLI Bridge (`handy_bridge.py`)

A zero-dependency CLI filter that pipes text to Interview Copilot without affecting external typing:

```powershell
# Direct speech ingestion
python desktop_companion\handy_bridge.py --text "My dictated speech"

# Stdin pipe mode
echo "Speech content" | python desktop_companion\handy_bridge.py
```

#!/usr/bin/env python3
"""
Handy Desktop Companion Bridge:
Zero-dependency pass-through CLI filter that connects cjpais/Handy offline speech-to-text
dictation with Interview Copilot AI.

Pass-Through Contract:
- Reads transcribed speech from stdin (or --text argument).
- Transmits ingestion request to Interview Copilot AI (http://127.0.0.1:8000/api/transcription/ingest).
- Immediately echoes original text to stdout for unhindered desktop pasting.
- Emits all diagnostics, warnings, and errors strictly to stderr.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
from typing import Optional


def process_bridge_input(
    text: str,
    session_id: Optional[str] = None,
    server_url: str = "http://127.0.0.1:8000",
    source: str = "mic",
    speaker_label: Optional[str] = None,
    provider: str = "handy",
) -> str:
    """
    Sends the transcribed text to Interview Copilot AI while writing
    the exact original text to stdout and diagnostics to stderr.
    """
    cleaned = text.strip()
    if not cleaned:
        sys.stdout.write(text)
        sys.stdout.flush()
        return text

    endpoint = f"{server_url.rstrip('/')}/api/transcription/ingest"
    payload = {
        "text": cleaned,
        "source": source,
        "speaker_label": speaker_label or ("Interviewer" if source in ("tab", "question") else "Me"),
        "provider": provider,
        "is_final": True,
        "auto_detect_questions": True,
    }
    if session_id:
        payload["session_id"] = session_id

    # Post to backend with tight 1.5s timeout
    try:
        req_data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=req_data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            if resp.status == 200:
                sys.stderr.write(
                    f"[HandyBridge] Ingested {len(cleaned)} chars to Interview Copilot ({source})\n"
                )
            else:
                sys.stderr.write(
                    f"[HandyBridge] Warning: Server returned status {resp.status}\n"
                )
    except urllib.error.HTTPError as he:
        sys.stderr.write(
            f"[HandyBridge] Server response error ({he.code}): {he.reason}\n"
        )
    except Exception as exc:
        sys.stderr.write(f"[HandyBridge] Warning: Ingestion failed ({exc})\n")

    # Critical pass-through: Write original text to stdout
    sys.stdout.write(text)
    sys.stdout.flush()
    return text


def main():
    parser = argparse.ArgumentParser(
        description="Handy Desktop Companion Bridge for Interview Copilot AI"
    )
    parser.add_argument(
        "--text",
        type=str,
        default=None,
        help="Text to ingest. If omitted, reads from stdin.",
    )
    parser.add_argument(
        "--session-id",
        type=str,
        default=None,
        help="Optional session UUID. Defaults to current active session.",
    )
    parser.add_argument(
        "--server-url",
        type=str,
        default="http://127.0.0.1:8000",
        help="Interview Copilot backend URL (default: http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--source",
        type=str,
        default="mic",
        choices=["mic", "tab", "question"],
        help="Audio source type: 'mic' (Candidate), 'tab' (Interviewer), 'question'",
    )
    parser.add_argument(
        "--speaker",
        type=str,
        default=None,
        help="Speaker display label (default: 'Me' for mic, 'Interviewer' for tab)",
    )

    args = parser.parse_args()

    if args.text is not None:
        input_text = args.text
    else:
        input_text = sys.stdin.read()

    process_bridge_input(
        text=input_text,
        session_id=args.session_id,
        server_url=args.server_url,
        source=args.source,
        speaker_label=args.speaker,
    )


if __name__ == "__main__":
    main()

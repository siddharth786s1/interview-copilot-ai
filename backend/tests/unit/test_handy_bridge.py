"""
Unit tests for desktop_companion/handy_bridge.py:
Verifies pass-through filter contract (stdin -> stdout) and error resilience.
"""
import io
import json
import sys
from unittest.mock import MagicMock, patch

import pytest


def test_handy_bridge_pass_through_stdout():
    from desktop_companion.handy_bridge import process_bridge_input

    input_text = "Testing offline speech pass-through to desktop window"

    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps({"status": "ok", "session_id": "s-1"}).encode("utf-8")
    mock_resp.status = 200

    with patch("urllib.request.urlopen", return_value=mock_resp) as mock_urlopen:
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        with patch("sys.stdout", stdout_buf), patch("sys.stderr", stderr_buf):
            result = process_bridge_input(
                text=input_text,
                session_id="s-1",
                server_url="http://127.0.0.1:8000",
                source="mic",
            )
            assert result == input_text
            assert stdout_buf.getvalue() == input_text

        assert mock_urlopen.called


def test_handy_bridge_resilient_on_server_offline():
    from desktop_companion.handy_bridge import process_bridge_input

    input_text = "Speech dictated while Interview Copilot server is starting"

    # Simulate network failure / server offline
    with patch("urllib.request.urlopen", side_effect=Exception("Connection refused")):
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        with patch("sys.stdout", stdout_buf), patch("sys.stderr", stderr_buf):
            result = process_bridge_input(
                text=input_text,
                session_id=None,
                server_url="http://127.0.0.1:8000",
            )
            # Crucial: stdout MUST still receive original text so Handy paste never breaks
            assert result == input_text
            assert stdout_buf.getvalue() == input_text
            # Diagnostic logged to stderr only
            assert "Warning" in stderr_buf.getvalue() or "error" in stderr_buf.getvalue().lower()

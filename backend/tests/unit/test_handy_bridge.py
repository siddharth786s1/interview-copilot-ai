"""
Unit tests for desktop_companion/handy_bridge.py:
Verifies pass-through filter contract (stdin -> stdout), JSON payload accuracy,
question source speaker defaults, and error resilience.
"""
import io
import json
from unittest.mock import MagicMock, patch


def test_handy_bridge_pass_through_stdout_200_ok():
    from desktop_companion.handy_bridge import process_bridge_input

    input_text = "Testing offline speech pass-through to desktop window"

    mock_resp = MagicMock()
    mock_resp.__enter__.return_value = mock_resp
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
                source="question",
            )
            assert result == input_text
            assert stdout_buf.getvalue() == input_text
            assert "Ingested" in stderr_buf.getvalue()

        assert mock_urlopen.called
        req = mock_urlopen.call_args[0][0]
        sent_payload = json.loads(req.data.decode("utf-8"))
        assert sent_payload["text"] == input_text
        assert sent_payload["provider"] == "handy"
        assert sent_payload["source"] == "question"
        assert sent_payload["speaker_label"] == "Interviewer"


def test_handy_bridge_resilient_on_server_offline():
    from desktop_companion.handy_bridge import process_bridge_input

    input_text = "Speech dictated while Interview Copilot server is starting"

    with patch("urllib.request.urlopen", side_effect=Exception("Connection refused")):
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        with patch("sys.stdout", stdout_buf), patch("sys.stderr", stderr_buf):
            result = process_bridge_input(
                text=input_text,
                session_id=None,
                server_url="http://127.0.0.1:8000",
            )
            assert result == input_text
            assert stdout_buf.getvalue() == input_text
            assert "Warning" in stderr_buf.getvalue() or "error" in stderr_buf.getvalue().lower()


def test_handy_bridge_cli_reads_stdin():
    from desktop_companion.handy_bridge import main

    input_text = "Piped transcription from stdin"
    mock_resp = MagicMock()
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.status = 200

    stdin_buf = io.StringIO(input_text)
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()

    with (
        patch("urllib.request.urlopen", return_value=mock_resp),
        patch("sys.argv", ["handy_bridge.py"]),
        patch("sys.stdin", stdin_buf),
        patch("sys.stdout", stdout_buf),
        patch("sys.stderr", stderr_buf),
    ):
        main()
        assert stdout_buf.getvalue() == input_text

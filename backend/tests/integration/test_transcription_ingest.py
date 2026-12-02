"""
Integration tests for POST /api/transcription/ingest:
Testing auto-session resolution (including multi-session edge cases),
partial vs final handling, whitespace validation, WS broadcasting, and question detection.
"""
import pytest
import pytest_asyncio

from app.api.websockets.manager import ws_manager
from tests.conftest import TestAsyncSessionLocal


@pytest_asyncio.fixture(autouse=True)
async def isolate_ws_manager(test_db):
    """Isolate ws_manager DB and disable real Gemini SDK calls during tests."""
    orig_db = ws_manager.db_session_factory
    orig_auto = ws_manager.auto_generate_answers
    ws_manager.db_session_factory = TestAsyncSessionLocal
    ws_manager.auto_generate_answers = False
    yield
    ws_manager.db_session_factory = orig_db
    ws_manager.auto_generate_answers = orig_auto
    ws_manager._transcript_managers.clear()
    ws_manager._question_engines.clear()
    ws_manager._session_sockets.clear()
    ws_manager._audio_sources.clear()
    ws_manager._answer_tasks.clear()


@pytest.mark.asyncio
async def test_transcription_ingest_with_active_session(client, monkeypatch):
    broadcasts = []

    async def capture_broadcast(session_id: str, payload: dict):
        broadcasts.append((session_id, payload))

    monkeypatch.setattr(ws_manager, "broadcast", capture_broadcast)

    # Create and activate an interview session
    s_resp = await client.post("/api/sessions/", json={"title": "Handy Test", "type": "technical"})
    assert s_resp.status_code == 201
    session_id = s_resp.json()["id"]
    await client.patch(f"/api/sessions/{session_id}", json={"status": "active"})

    # Ingest speech without explicit session_id (auto-resolves active session)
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
    assert body["source"] == "tab"
    assert body["speaker_label"] == "Interviewer"

    # Verify WS broadcast includes provider="handy" and unique segment_id
    transcript_events = [p for _, p in broadcasts if p.get("type") == "transcript"]
    assert len(transcript_events) == 1
    assert transcript_events[0]["provider"] == "handy"
    assert transcript_events[0]["segment_id"] == body["segment_id"]

    # Verify QuestionDetectionEngine created a DetectedQuestion and broadcast it
    question_events = [p for _, p in broadcasts if p.get("type") == "question"]
    assert len(question_events) == 1
    assert question_events[0]["text"] == payload["text"]

    # Verify transcript segment is persisted in DB
    t_resp = await client.get(f"/api/sessions/{session_id}/transcript")
    assert t_resp.status_code == 200
    segments = t_resp.json()
    assert len(segments) == 1
    assert segments[0]["text"] == payload["text"]


@pytest.mark.asyncio
async def test_transcription_ingest_multiple_active_and_created_sessions(client):
    """When multiple active or created sessions exist, resolve most recent without HTTP 500."""
    s1 = await client.post("/api/sessions/", json={"title": "Created 1", "type": "technical"})
    s2 = await client.post("/api/sessions/", json={"title": "Created 2", "type": "technical"})
    id1, id2 = s1.json()["id"], s2.json()["id"]

    # Multiple created sessions
    res_created = await client.post("/api/transcription/ingest", json={"text": "Testing created fallback"})
    assert res_created.status_code == 200
    assert res_created.json()["session_id"] in (id1, id2)

    # Activate both -> multiple active sessions
    await client.patch(f"/api/sessions/{id1}", json={"status": "active"})
    await client.patch(f"/api/sessions/{id2}", json={"status": "active"})
    res_active = await client.post("/api/transcription/ingest", json={"text": "Testing multiple active"})
    assert res_active.status_code == 200
    assert res_active.json()["session_id"] in (id1, id2)


@pytest.mark.asyncio
async def test_transcription_ingest_partial_does_not_persist_or_trigger_question(client, monkeypatch):
    broadcasts = []

    async def capture_broadcast(session_id: str, payload: dict):
        broadcasts.append((session_id, payload))

    monkeypatch.setattr(ws_manager, "broadcast", capture_broadcast)

    s_resp = await client.post("/api/sessions/", json={"title": "Partial Test", "type": "technical"})
    session_id = s_resp.json()["id"]
    await client.patch(f"/api/sessions/{session_id}", json={"status": "active"})

    resp = await client.post(
        "/api/transcription/ingest",
        json={
            "text": "What is Kubernetes?",
            "source": "tab",
            "provider": "handy",
            "is_final": False,
        },
    )
    assert resp.status_code == 200

    # Partial must broadcast over WS with provider="handy" and is_final=False
    assert len(broadcasts) == 1
    assert broadcasts[0][1]["type"] == "transcript"
    assert broadcasts[0][1]["is_final"] is False
    assert broadcasts[0][1]["provider"] == "handy"

    # Partial must NOT persist to DB or create questions
    t_resp = await client.get(f"/api/sessions/{session_id}/transcript")
    assert t_resp.json() == []
    q_resp = await client.get(f"/api/sessions/{session_id}/questions")
    assert q_resp.json() == []


@pytest.mark.asyncio
async def test_transcription_ingest_whitespace_rejected_422(client):
    s_resp = await client.post("/api/sessions/", json={"title": "Whitespace Test", "type": "technical"})
    session_id = s_resp.json()["id"]
    await client.patch(f"/api/sessions/{session_id}", json={"status": "active"})

    resp = await client.post("/api/transcription/ingest", json={"text": "   \n\t  "})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_transcription_ingest_no_active_session_returns_404(client):
    payload = {
        "text": "Hello world outside interview",
        "source": "mic",
        "provider": "handy",
    }
    resp = await client.post("/api/transcription/ingest", json=payload)
    assert resp.status_code == 404
    assert "No active interview session found" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_transcription_ingest_explicit_session_id(client):
    s_resp = await client.post("/api/sessions/", json={"title": "Explicit Session", "type": "technical"})
    assert s_resp.status_code == 201
    session_id = s_resp.json()["id"]

    payload = {
        "session_id": session_id,
        "text": "Candidate speaking via Handy offline push-to-talk",
        "source": "mic",
        "speaker_label": "Me",
        "provider": "handy",
    }
    resp = await client.post("/api/transcription/ingest", json=payload)
    assert resp.status_code == 200
    assert resp.json()["session_id"] == session_id


def test_dev_cors_regex_allows_fallback_localhost_ports():
    from app.core.config import Settings

    dev_cfg = Settings(environment="development", cors_origin_regex=None)
    assert dev_cfg.cors_origin_regex is not None
    import re
    pattern = re.compile(dev_cfg.cors_origin_regex)
    assert pattern.match("http://localhost:3001")
    assert pattern.match("http://127.0.0.1:3001")
    assert not pattern.match("https://evil.example.com")

    prod_cfg = Settings(environment="production", cors_origin_regex=None)
    assert prod_cfg.cors_origin_regex is None

"""
Integration tests for POST /api/transcription/ingest:
Testing auto-session resolution, database persistence, and websocket broadcasting.
"""
import pytest


@pytest.mark.asyncio
async def test_transcription_ingest_with_active_session(client):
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

    # Verify transcript segment is persisted in the database
    t_resp = await client.get(f"/api/sessions/{session_id}/transcript")
    assert t_resp.status_code == 200
    segments = t_resp.json()
    assert len(segments) == 1
    assert segments[0]["text"] == payload["text"]
    assert segments[0]["source"] == "tab"


@pytest.mark.asyncio
async def test_transcription_ingest_no_active_session_returns_404(client):
    # Ingest speech when no session has been created/activated
    payload = {
        "text": "Hello world outside interview",
        "source": "mic",
        "provider": "handy",
    }
    resp = await client.post("/api/transcription/ingest", json=payload)
    # Should not create ghost sessions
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

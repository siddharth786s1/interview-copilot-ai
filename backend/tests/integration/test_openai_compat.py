"""
Integration tests for OpenAI-compatible endpoint:
POST /v1/chat/completions used by Handy's custom LLM post-processing setting.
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
async def test_openai_chat_completions_ingests_and_echoes(client):
    s_resp = await client.post("/api/sessions/", json={"title": "Handy LLM Test", "type": "technical"})
    assert s_resp.status_code == 201
    session_id = s_resp.json()["id"]
    await client.patch(f"/api/sessions/{session_id}", json={"status": "active"})

    speech_text = "I have 6 years of experience architecting distributed event-driven systems with Kafka."
    handy_payload = {
        "model": "handy-local",
        "messages": [
            {"role": "user", "content": speech_text}
        ]
    }
    res = await client.post("/v1/chat/completions", json=handy_payload)
    assert res.status_code == 200
    body = res.json()
    assert body["object"] == "chat.completion"
    assert len(body["choices"]) == 1
    assert body["choices"][0]["message"]["content"] == speech_text

    t_resp = await client.get(f"/api/sessions/{session_id}/transcript")
    assert t_resp.status_code == 200
    segments = t_resp.json()
    assert len(segments) == 1
    assert segments[0]["text"] == speech_text
    assert segments[0]["speaker_label"] == "Me"


@pytest.mark.asyncio
async def test_openai_chat_completions_whitespace_and_null_multimodal_text(client):
    s_resp = await client.post("/api/sessions/", json={"title": "Handy Edge Test", "type": "technical"})
    session_id = s_resp.json()["id"]
    await client.patch(f"/api/sessions/{session_id}", json={"status": "active"})

    # 1. Multimodal content with {"type": "text", "text": None} must not crash with HTTP 500
    null_part_payload = {
        "model": "handy-local",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": None},
                    {"type": "text", "text": "Multimodal dictation works"},
                ],
            }
        ],
    }
    res = await client.post("/v1/chat/completions", json=null_part_payload)
    assert res.status_code == 200
    assert res.json()["choices"][0]["message"]["content"] == "Multimodal dictation works"

    # 2. Whitespace-only content must echo cleanly without creating empty transcript rows
    ws_payload = {
        "model": "handy-local",
        "messages": [{"role": "user", "content": "   \t\n  "}],
    }
    res_ws = await client.post("/v1/chat/completions", json=ws_payload)
    assert res_ws.status_code == 200

    t_resp = await client.get(f"/api/sessions/{session_id}/transcript")
    segments = t_resp.json()
    assert len(segments) == 1
    assert segments[0]["text"] == "Multimodal dictation works"


@pytest.mark.asyncio
async def test_openai_chat_completions_no_active_session(client):
    handy_payload = {
        "model": "handy-local",
        "messages": [
            {"role": "user", "content": "Text outside interview session"}
        ]
    }
    res = await client.post("/v1/chat/completions", json=handy_payload)
    assert res.status_code == 200
    assert res.json()["choices"][0]["message"]["content"] == "Text outside interview session"

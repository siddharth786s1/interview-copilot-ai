"""
Integration tests for OpenAI-compatible endpoint:
POST /v1/chat/completions used by Handy's custom LLM post-processing setting.
"""
import pytest


@pytest.mark.asyncio
async def test_openai_chat_completions_ingests_and_echoes(client):
    # Setup active interview session
    s_resp = await client.post("/api/sessions/", json={"title": "Handy LLM Test", "type": "technical"})
    assert s_resp.status_code == 201
    session_id = s_resp.json()["id"]
    await client.patch(f"/api/sessions/{session_id}", json={"status": "active"})

    # Handy sends standard OpenAI chat payload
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
    # Must echo exact text so Handy desktop immediately types it without interference
    assert body["choices"][0]["message"]["content"] == speech_text

    # Verify session received the ingested transcript
    t_resp = await client.get(f"/api/sessions/{session_id}/transcript")
    assert t_resp.status_code == 200
    segments = t_resp.json()
    assert len(segments) == 1
    assert segments[0]["text"] == speech_text
    assert segments[0]["speaker_label"] == "Me"


@pytest.mark.asyncio
async def test_openai_chat_completions_no_active_session(client):
    handy_payload = {
        "model": "handy-local",
        "messages": [
            {"role": "user", "content": "Text outside interview session"}
        ]
    }
    res = await client.post("/v1/chat/completions", json=handy_payload)
    # Should still succeed and echo cleanly to prevent Handy desktop app error, but log warning
    assert res.status_code == 200
    assert res.json()["choices"][0]["message"]["content"] == "Text outside interview session"

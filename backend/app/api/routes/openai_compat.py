"""
OpenAI-compatible chat completion router:
Intercepts Handy's post-processing completion requests, ingests the transcribed speech
into the active interview session, and immediately echoes back the text for desktop typing.
"""
import logging
import time
from typing import Optional

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.api.routes.transcription import _resolve_session, ingest_transcription
from app.database.connection import get_session
from app.schemas.openai_compat import (
    ChatCompletionChoice,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatCompletionResponseMessage,
)
from app.schemas.transcription import TranscriptionIngestInput

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post(
    "/chat/completions",
    response_model=ChatCompletionResponse,
    status_code=status.HTTP_200_OK,
)
async def chat_completions(
    payload: ChatCompletionRequest,
    db: AsyncSession = Depends(get_session),
):
    """
    OpenAI-compatible endpoint for Handy custom LLM integration.
    Extracts transcribed speech, ingests it into active interview session,
    and returns exact text so Handy pastes it immediately into the active window.
    """
    # Extract the user text from messages
    text_content = ""
    for msg in reversed(payload.messages):
        if msg.role == "user" and msg.content:
            if isinstance(msg.content, str):
                text_content = msg.content
                break
            elif isinstance(msg.content, list):
                # Multimodal or chunk list
                parts = [
                    p.get("text", "")
                    for p in msg.content
                    if isinstance(p, dict) and "text" in p
                ]
                text_content = " ".join(parts).strip()
                break

    if not text_content:
        return ChatCompletionResponse(
            created=int(time.time()),
            choices=[
                ChatCompletionChoice(
                    message=ChatCompletionResponseMessage(content="")
                )
            ],
        )

    # Ingest into active interview session if available
    try:
        ingest_input = TranscriptionIngestInput(
            text=text_content,
            source="mic",
            speaker_label="Me",
            provider="handy",
            is_final=True,
            auto_detect_questions=True,
        )
        await ingest_transcription(ingest_input, db)
    except Exception as e:
        # If no active session or DB error, log and continue echoing so Handy desktop paste doesn't fail
        logger.warning(
            "Handy OpenAI completion received but not ingested into session: %s", e
        )

    return ChatCompletionResponse(
        created=int(time.time()),
        choices=[
            ChatCompletionChoice(
                message=ChatCompletionResponseMessage(content=text_content)
            )
        ],
    )

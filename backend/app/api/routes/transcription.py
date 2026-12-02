"""
Transcription Ingestion API route:
Allows Handy and external offline STT companions to ingest transcribed text into active sessions.
"""
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import func, select

from app.api.websockets.manager import ws_manager
from app.database.connection import get_session
from app.models.session import Session, TranscriptSegment
from app.schemas.transcription import TranscriptionIngestInput, TranscriptionIngestResponse

logger = logging.getLogger(__name__)
router = APIRouter()


async def _resolve_session(
    db: AsyncSession, session_id: Optional[str] = None
) -> Session:
    """
    Resolves the target session:
    1. If session_id is provided, fetch that exact session.
    2. If not provided, find the most recent active session.
    3. If none active, find the most recently created session.
    4. If none found, raise 404 error (never create ghost sessions).
    """
    if session_id:
        result = await db.execute(select(Session).where(Session.id == session_id))
        sess = result.scalar_one_or_none()
        if not sess:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Session '{session_id}' not found.",
            )
        return sess

    # Find most recent active session safely (tolerant of >1 active rows)
    active_res = await db.execute(
        select(Session)
        .where(Session.status == "active")
        .order_by(Session.created_at.desc())
        .limit(1)
    )
    active_sess = active_res.scalars().first()
    if active_sess:
        return active_sess

    # Fallback to most recently created session
    created_res = await db.execute(
        select(Session)
        .where(Session.status == "created")
        .order_by(Session.created_at.desc())
        .limit(1)
    )
    created_sess = created_res.scalars().first()
    if created_sess:
        return created_sess

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="No active interview session found. Please start a session first.",
    )


@router.post(
    "/ingest",
    response_model=TranscriptionIngestResponse,
    status_code=status.HTTP_200_OK,
)
async def ingest_transcription(
    payload: TranscriptionIngestInput,
    db: AsyncSession = Depends(get_session),
):
    """
    Ingest finalized or partial text from Handy or external offline STT companion.
    - When is_final=True: persists TranscriptSegment, broadcasts WebSocket event,
      and evaluates QuestionDetectionEngine.
    - When is_final=False: broadcasts partial WebSocket event only without polluting
      database history or triggering premature answer generation.
    """
    cleaned_text = payload.text.strip()
    if not cleaned_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Transcription text must not be empty or whitespace only.",
        )

    target_session = await _resolve_session(db, payload.session_id)
    session_id = target_session.id

    speaker_label = payload.speaker_label or (
        "Interviewer" if payload.source in ("tab", "question") else "Me"
    )
    now = datetime.now(timezone.utc)

    if not payload.is_final:
        partial_id = f"partial-{session_id}-{int(now.timestamp() * 1000)}"
        await ws_manager.broadcast(
            session_id,
            {
                "type": "transcript",
                "session_id": session_id,
                "segment_id": partial_id,
                "source": payload.source,
                "speaker_label": speaker_label,
                "text": cleaned_text,
                "is_final": False,
                "timestamp": now.isoformat(),
                "sequence": 0,
                "language": payload.language,
                "provider": payload.provider,
                "latency_ms": payload.latency_ms or 0,
            },
        )
        return TranscriptionIngestResponse(
            status="ok",
            session_id=session_id,
            segment_id=partial_id,
            text=cleaned_text,
            source=payload.source,
            speaker_label=speaker_label,
        )

    # Determine sequence number for finalized persistence
    seq_res = await db.execute(
        select(func.max(TranscriptSegment.sequence)).where(
            TranscriptSegment.session_id == session_id
        )
    )
    max_seq = seq_res.scalar()
    seq = (max_seq or 0) + 1

    segment = TranscriptSegment(
        session_id=session_id,
        source=payload.source,
        speaker_label=speaker_label,
        text=cleaned_text,
        is_final=True,
        sequence=seq,
        timestamp=now,
    )
    db.add(segment)
    await db.commit()
    await db.refresh(segment)

    # Broadcast event to session WebSocket subscribers with canonical DB segment_id
    ws_event = {
        "type": "transcript",
        "session_id": session_id,
        "segment_id": segment.id,
        "source": segment.source,
        "speaker_label": segment.speaker_label,
        "text": segment.text,
        "is_final": True,
        "timestamp": segment.timestamp.isoformat(),
        "sequence": segment.sequence,
        "language": payload.language,
        "provider": payload.provider,
        "latency_ms": payload.latency_ms or 0,
    }
    await ws_manager.broadcast(session_id, ws_event)

    # Evaluate for questions and AI coaching
    q_engine = ws_manager.get_or_create_question_engine(session_id)
    if payload.source == "mic" and not payload.auto_detect_questions:
        q_engine.record_user_speech(cleaned_text)
    else:
        q_event = q_engine.process_segment(
            text=cleaned_text,
            source=payload.source,
            segment_id=segment.id,
        )
        if q_event is not None:
            await ws_manager._persist_and_broadcast_question(q_event)

    logger.info(
        "Ingested offline transcription for session %s (source=%s, provider=%s, length=%d)",
        session_id,
        payload.source,
        payload.provider,
        len(cleaned_text),
    )

    return TranscriptionIngestResponse(
        status="ok",
        session_id=session_id,
        segment_id=segment.id,
        text=cleaned_text,
        source=segment.source,
        speaker_label=segment.speaker_label,
    )

"""
Pydantic schemas for external and offline speech-to-text transcription ingestion.
"""
from typing import Literal, Optional
from pydantic import BaseModel, Field


class TranscriptionIngestInput(BaseModel):
    session_id: Optional[str] = Field(
        default=None,
        description="Target session UUID. If omitted, automatically routes to the current active session.",
    )
    text: str = Field(
        min_length=1,
        max_length=10000,
        description="Transcribed text from Handy or external STT.",
    )
    source: Literal["mic", "tab", "question"] = Field(
        default="mic",
        description="Audio source: 'mic' (Candidate), 'tab' (Interviewer), or 'question'.",
    )
    speaker_label: Optional[str] = Field(
        default="Me",
        description="Speaker display label.",
    )
    is_final: bool = Field(
        default=True,
        description="Whether the transcription chunk is finalized.",
    )
    language: str = Field(
        default="en",
        description="Language of speech.",
    )
    provider: str = Field(
        default="handy",
        description="Origin provider identifier.",
    )
    latency_ms: Optional[int] = Field(
        default=0,
        description="Transcription inference latency in milliseconds.",
    )
    auto_detect_questions: bool = Field(
        default=True,
        description="Whether to run question detection and trigger answers.",
    )


class TranscriptionIngestResponse(BaseModel):
    status: str = "ok"
    session_id: str
    segment_id: str
    text: str
    source: str
    speaker_label: str

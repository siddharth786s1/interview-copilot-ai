"""
Pydantic schemas for OpenAI-compatible chat completion endpoints.
Used by Handy's custom LLM post-processing hook across Windows, macOS, and Linux.
"""
from typing import Any, List, Optional
from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: str = "user"
    content: Any


class ChatCompletionRequest(BaseModel):
    model: Optional[str] = "handy-local"
    messages: List[ChatMessage] = Field(default_factory=list)
    stream: Optional[bool] = False


class ChatCompletionResponseMessage(BaseModel):
    role: str = "assistant"
    content: str


class ChatCompletionChoice(BaseModel):
    index: int = 0
    message: ChatCompletionResponseMessage
    finish_reason: str = "stop"


class ChatCompletionResponse(BaseModel):
    id: str = "chatcmpl-handy-ingest"
    object: str = "chat.completion"
    created: int = 1700000000
    model: str = "interview-copilot-handy"
    choices: List[ChatCompletionChoice]

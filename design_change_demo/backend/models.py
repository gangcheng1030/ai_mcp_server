from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class AnalysisStatus(str, Enum):
    TRANSCRIBING = "transcribing"
    PENDING = "pending"
    GENERATING = "generating"
    COMPLETED = "completed"
    DISCARDED = "discarded"
    FAILED = "failed"


class SendMessageRequest(BaseModel):
    session_id: str
    message: str


class SuggestionDimension(BaseModel):
    question: str
    options: list[str]


class AnalysisResult(BaseModel):
    answer: str
    reason: str
    overthrow: bool = False
    referenced_image: Optional[str] = None
    summary: Optional[str] = None
    suggestion: Optional[str] = None
    suggestion_prompts: Optional[list[SuggestionDimension]] = None
    rule_violated: bool = False


class MessageRecord(BaseModel):
    message_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    content: str
    timestamp: float = Field(default_factory=time.time)
    status: AnalysisStatus = AnalysisStatus.PENDING
    analysis: Optional[AnalysisResult] = None
    image_path: Optional[str] = None
    image_error: Optional[str] = None
    gen_mode: Optional[str] = None
    image_label: Optional[str] = None
    msg_type: str = "text"
    audio_path: Optional[str] = None
    transcript: Optional[str] = None
    accumulated_summary: Optional[str] = None


class ApiResponse(BaseModel):
    code: int = 0
    message: str = "ok"
    data: object = None

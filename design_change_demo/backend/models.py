from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class AnalysisStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    DISCARDED = "discarded"
    FAILED = "failed"


class SendMessageRequest(BaseModel):
    session_id: str
    message: str


class AnalysisResult(BaseModel):
    answer: str
    reason: str


class MessageRecord(BaseModel):
    message_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    content: str
    timestamp: float = Field(default_factory=time.time)
    status: AnalysisStatus = AnalysisStatus.PENDING
    analysis: Optional[AnalysisResult] = None


class ApiResponse(BaseModel):
    code: int = 0
    message: str = "ok"
    data: object = None

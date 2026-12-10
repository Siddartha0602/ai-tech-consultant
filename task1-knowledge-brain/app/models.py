from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class Citation(BaseModel):
    article_url: str
    title: str
    category: str | None = None
    folder: str | None = None
    image_refs: list[str] = Field(default_factory=list)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=2)
    min_confidence: float = Field(default=0.65, ge=0.0, le=1.0)


class EscalationTask(BaseModel):
    task_id: str
    question: str
    created_at: datetime
    status: Literal["open", "resolved"] = "open"
    expert_answer: str | None = None


class AskResponse(BaseModel):
    answered: bool
    confidence: float
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    escalation_task_id: str | None = None


class ExpertResolutionRequest(BaseModel):
    task_id: str
    expert_answer: str = Field(..., min_length=3)
    category: str = "Human Escalations"
    folder: str = "Expert Resolutions"


class SyncRequest(BaseModel):
    sitemap_url: str = "https://support.brilliantdirectories.com/support/sitemap.xml"
    max_concurrency: int = Field(default=3, ge=1, le=8)
    delay_seconds: float = Field(default=0.6, ge=0.2, le=5.0)
    checkpoint_file: str = ".sync_checkpoint.json"
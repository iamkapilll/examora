"""Validated payloads and responses for Phase 3 proctoring APIs."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.proctoring import EventSeverity, ReviewStatus


class ConsentRequest(BaseModel):
    granted: bool
    policy_version: str | None = Field(default=None, min_length=1, max_length=32)


class ConsentResponse(BaseModel):
    granted: bool
    policy_version: str | None
    granted_at: datetime | None
    withdrawn_at: datetime | None


class EnrollmentRequest(BaseModel):
    frames: list[str] = Field(min_length=1, max_length=8)

    @field_validator("frames")
    @classmethod
    def validate_frame_sizes(cls, frames: list[str]) -> list[str]:
        # Hard ceiling limits request memory before configurable image validation.
        if any(len(frame) > 3_400_000 for frame in frames):
            raise ValueError("Each enrollment frame must be at most 2.5 MB decoded.")
        return frames


class EnrollmentStatusResponse(BaseModel):
    enrolled: bool
    backend: str | None = None
    model: str | None = None
    dimension: int | None = None
    sample_count: int | None = None
    quality_score: float | None = None
    enrolled_at: datetime | None = None


class SessionCreateRequest(BaseModel):
    label: str = Field(default="Proctoring session", min_length=1, max_length=120)
    client_metadata: dict[str, Any] = Field(default_factory=dict, max_length=20)


class SessionResponse(BaseModel):
    id: UUID
    user_id: UUID
    label: str
    status: str
    started_at: datetime
    ended_at: datetime | None
    last_activity_at: datetime | None
    frame_count: int
    event_count: int
    termination_reason: str | None
    details: dict[str, Any]


class SessionListResponse(BaseModel):
    sessions: list[SessionResponse]
    total: int


class FrameAnalysisRequest(BaseModel):
    frame: str = Field(min_length=1, max_length=3_400_000)


class BrowserObservationRequest(BaseModel):
    event_type: str = Field(min_length=1, max_length=64)
    occurred_at: str | None = Field(default=None, max_length=64)
    duration_seconds: float | None = Field(default=None, ge=0, le=86400)
    confidence: float | None = Field(default=None, ge=0, le=1)
    details: dict[str, Any] = Field(default_factory=dict, max_length=20)


class AudioObservationRequest(BaseModel):
    rms: float = Field(ge=0, le=1)
    peak: float = Field(ge=0, le=1)
    duration_seconds: float = Field(ge=0, le=60)
    occurred_at: str | None = Field(default=None, max_length=64)
    event_type: str = Field(default="audio_sustained_sound", max_length=64)
    details: dict[str, Any] = Field(default_factory=dict, max_length=20)


class ReviewRequest(BaseModel):
    status: ReviewStatus
    notes: str | None = Field(default=None, max_length=4000)


class EventListResponse(BaseModel):
    events: list[dict[str, Any]]
    total: int


class AdminSessionSummary(BaseModel):
    id: UUID
    user_id: UUID
    student_name: str
    student_email: str
    label: str
    status: str
    started_at: datetime
    ended_at: datetime | None
    frame_count: int
    event_count: int
    pending_review_count: int


class AdminSessionListResponse(BaseModel):
    sessions: list[AdminSessionSummary]
    total: int


class ProctoringEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: UUID
    user_id: UUID
    event_type: str
    category: str
    severity: EventSeverity
    confidence: float | None
    duration_seconds: float | None
    occurred_at: datetime
    review_status: ReviewStatus
    review_notes: str | None
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    details: dict[str, Any]

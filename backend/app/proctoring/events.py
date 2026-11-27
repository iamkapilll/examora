"""Persistence and human review for observational proctoring events."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.proctoring import (
    EventSeverity,
    ProctoringEvent,
    ProctoringSession,
    ReviewStatus,
)
from app.models.user import User
from app.proctoring.browser import sanitize_details
from app.proctoring.config import ProctoringSettings, get_proctoring_settings
from app.proctoring.rules import evaluate_event


def serialize_event(event: ProctoringEvent) -> dict[str, Any]:
    return {
        "id": str(event.id),
        "session_id": str(event.session_id),
        "user_id": str(event.user_id),
        "event_type": event.event_type,
        "category": event.category,
        "severity": event.severity.value,
        "confidence": event.confidence,
        "duration_seconds": event.duration_seconds,
        "occurred_at": _as_utc(event.occurred_at).isoformat(),
        "review_status": event.review_status.value,
        "review_notes": event.review_notes,
        "reviewed_by": str(event.reviewed_by) if event.reviewed_by else None,
        "reviewed_at": _as_utc(event.reviewed_at).isoformat() if event.reviewed_at else None,
        "details": dict(event.details or {}),
    }


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def create_observation(
    database: Session,
    session: ProctoringSession,
    event_type: str,
    *,
    occurred_at: datetime | None = None,
    duration_seconds: float = 0.0,
    confidence: float | None = None,
    details: dict[str, Any] | None = None,
    settings: ProctoringSettings | None = None,
) -> ProctoringEvent | None:
    """Apply the shared rule catalog and persist an eligible observation."""

    resolved = settings or get_proctoring_settings()
    timestamp = _as_utc(occurred_at or datetime.now(UTC))
    latest = database.scalar(
        select(ProctoringEvent)
        .where(
            ProctoringEvent.session_id == session.id,
            ProctoringEvent.event_type == event_type,
        )
        .order_by(ProctoringEvent.occurred_at.desc())
        .limit(1)
    )
    count = int(
        database.scalar(
            select(func.count())
            .select_from(ProctoringEvent)
            .where(
                ProctoringEvent.session_id == session.id,
                ProctoringEvent.event_type == event_type,
            )
        )
        or 0
    )
    decision = evaluate_event(
        event_type,
        occurred_at=timestamp,
        duration_seconds=duration_seconds,
        previous_occurred_at=_as_utc(latest.occurred_at) if latest else None,
        occurrence_count=count,
        confidence=confidence,
        settings=resolved,
    )
    if not decision.emitted or decision.severity is None or decision.category is None:
        return None

    event_details = sanitize_details(details)
    event_details["rule_reasons"] = list(decision.reasons)
    event = ProctoringEvent(
        session_id=session.id,
        user_id=session.user_id,
        event_type=event_type,
        category=decision.category,
        severity=decision.severity,
        confidence=decision.confidence,
        duration_seconds=decision.duration_seconds,
        occurred_at=timestamp,
        review_status=ReviewStatus.PENDING,
        dedupe_key=decision.dedupe_key,
        details=event_details,
    )
    database.add(event)
    session.event_count += 1
    database.flush()
    return event


def list_events(
    database: Session,
    *,
    session_id: UUID | None = None,
    user_id: UUID | None = None,
    review_status: ReviewStatus | None = None,
    category: str | None = None,
    severity: EventSeverity | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[ProctoringEvent], int]:
    query = select(ProctoringEvent)
    count_query = select(func.count()).select_from(ProctoringEvent)
    predicates = []
    if session_id is not None:
        predicates.append(ProctoringEvent.session_id == session_id)
    if user_id is not None:
        predicates.append(ProctoringEvent.user_id == user_id)
    if review_status is not None:
        predicates.append(ProctoringEvent.review_status == review_status)
    if category is not None:
        predicates.append(ProctoringEvent.category == category)
    if severity is not None:
        predicates.append(ProctoringEvent.severity == severity)
    if predicates:
        query = query.where(*predicates)
        count_query = count_query.where(*predicates)
    total = int(database.scalar(count_query) or 0)
    rows = list(
        database.scalars(
            query.order_by(ProctoringEvent.occurred_at.desc()).offset(offset).limit(limit)
        )
    )
    return rows, total


def review_event(
    database: Session,
    event: ProctoringEvent,
    reviewer: User,
    *,
    review_status: ReviewStatus,
    notes: str | None,
) -> ProctoringEvent:
    """Record an administrator's review without changing the source event."""

    event.review_status = review_status
    event.review_notes = (notes or "").strip()[:4000] or None
    event.reviewed_by = reviewer.id
    event.reviewed_at = datetime.now(UTC)
    database.commit()
    database.refresh(event)
    return event

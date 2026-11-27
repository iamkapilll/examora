"""Proctoring session lifecycle with ownership and expiry enforcement."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.proctoring import (
    FaceEnrollment,
    ProctoringSession,
    SessionStatus,
)
from app.models.user import User
from app.proctoring.config import ProctoringSettings, get_proctoring_settings
from app.proctoring.enrollment import has_active_consent


class SessionError(ValueError):
    """Base class for session lifecycle errors."""


class ConsentRequiredForSession(SessionError):
    """Raised when a session is requested without biometric consent."""


class SessionNotFound(SessionError):
    """Raised when a session does not exist for this student."""


class SessionNotActive(SessionError):
    """Raised when an operation requires an active session."""


class FrameLimitReached(SessionError):
    """Raised when a session has consumed its frame budget."""


class FrameRateLimited(SessionError):
    """Raised when frames arrive faster than the configured interval."""


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite drops timezone information; normalize on read."""

    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def serialize_session(session: ProctoringSession) -> dict[str, Any]:
    return {
        "id": str(session.id),
        "label": session.label,
        "status": session.status.value,
        "started_at": as_utc(session.started_at).isoformat() if session.started_at else None,
        "ended_at": as_utc(session.ended_at).isoformat() if session.ended_at else None,
        "last_activity_at": (
            as_utc(session.last_activity_at).isoformat() if session.last_activity_at else None
        ),
        "frame_count": session.frame_count,
        "event_count": session.event_count,
        "termination_reason": session.termination_reason,
        "details": dict(session.details or {}),
    }


def _expire_stale(
    database: Session, settings: ProctoringSettings, user_id: UUID | None = None
) -> int:
    now = utcnow()
    query = select(ProctoringSession).where(ProctoringSession.status == SessionStatus.ACTIVE)
    if user_id is not None:
        query = query.where(ProctoringSession.user_id == user_id)
    expired = 0
    for session in database.scalars(query):
        started = as_utc(session.started_at)
        if started is None:
            continue
        if now - started >= timedelta(minutes=settings.session_max_duration_minutes):
            session.status = SessionStatus.EXPIRED
            session.ended_at = now
            session.termination_reason = "Session expired automatically."
            expired += 1
    if expired:
        database.commit()
    return expired


def expire_stale_sessions(
    database: Session,
    *,
    settings: ProctoringSettings | None = None,
    user_id: UUID | None = None,
) -> int:
    """Expire overlong observation sessions; this never changes an exam."""

    return _expire_stale(database, settings or get_proctoring_settings(), user_id)


def get_session_for_user(
    database: Session, user_id: UUID, session_id: UUID
) -> ProctoringSession | None:
    _expire_stale(database, get_proctoring_settings(), user_id)
    return database.scalar(
        select(ProctoringSession).where(
            ProctoringSession.id == session_id,
            ProctoringSession.user_id == user_id,
        )
    )


def list_sessions_for_user(
    database: Session, user_id: UUID, *, limit: int = 50
) -> list[ProctoringSession]:
    _expire_stale(database, get_proctoring_settings(), user_id)
    return list(
        database.scalars(
            select(ProctoringSession)
            .where(ProctoringSession.user_id == user_id)
            .order_by(ProctoringSession.started_at.desc())
            .limit(limit)
        )
    )


def get_active_session(database: Session, user_id: UUID) -> ProctoringSession | None:
    return database.scalar(
        select(ProctoringSession)
        .where(
            ProctoringSession.user_id == user_id,
            ProctoringSession.status == SessionStatus.ACTIVE,
        )
        .order_by(ProctoringSession.started_at.desc())
    )


def create_session(
    database: Session,
    user: User,
    *,
    label: str = "Proctoring session",
    settings: ProctoringSettings | None = None,
    client_metadata: dict[str, Any] | None = None,
) -> ProctoringSession:
    resolved = settings or get_proctoring_settings()
    if not resolved.enabled:
        raise SessionError("Proctoring is disabled by configuration.")
    if not has_active_consent(database, user.id, resolved):
        raise ConsentRequiredForSession(
            "Active biometric consent is required before starting a proctoring session."
        )
    _expire_stale(database, resolved, user.id)
    active = get_active_session(database, user.id)
    if active is not None:
        raise SessionError("An active proctoring session already exists for this student.")

    enrollment = database.scalar(select(FaceEnrollment).where(FaceEnrollment.user_id == user.id))
    now = utcnow()
    session = ProctoringSession(
        user_id=user.id,
        enrollment_id=enrollment.id if enrollment else None,
        status=SessionStatus.ACTIVE,
        label=label[:120],
        started_at=now,
        last_activity_at=now,
        details={
            "raw_media_recorded": False,
            "browser_monitoring": "best_effort",
            "operational_verification": resolved.operational_verification_enabled,
            "client": _safe_client_metadata(client_metadata),
        },
    )
    database.add(session)
    database.commit()
    database.refresh(session)
    return session


def _safe_client_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    if not metadata:
        return {}
    allowed = {}
    for key in ("browser", "platform", "camera_label_hash", "sample_interval_seconds"):
        value = metadata.get(key)
        if isinstance(value, str | int | float | bool) or value is None:
            allowed[key] = value if not isinstance(value, str) else value[:120]
    return allowed


def require_active(session: ProctoringSession) -> None:
    if session.status != SessionStatus.ACTIVE:
        raise SessionNotActive(
            f"Session is {session.status.value}; no further observations are accepted."
        )


def _frame_interval_details(session: ProctoringSession) -> datetime | None:
    value = (session.details or {}).get("last_frame_at")
    if not value:
        return None
    try:
        return as_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


def record_frame_received(
    session: ProctoringSession,
    *,
    settings: ProctoringSettings | None = None,
) -> None:
    resolved = settings or get_proctoring_settings()
    require_active(session)
    if session.frame_count >= resolved.max_frames_per_session:
        raise FrameLimitReached(
            "The frame budget for this session is exhausted. End the session and start a new one."
        )
    now = utcnow()
    previous = _frame_interval_details(session)
    if (
        previous is not None
        and resolved.min_frame_interval_seconds > 0
        and (now - previous).total_seconds() < resolved.min_frame_interval_seconds
    ):
        raise FrameRateLimited("Frames are arriving faster than the configured sampling interval.")
    session.frame_count += 1
    session.last_activity_at = now
    session.details = {**(session.details or {}), "last_frame_at": now.isoformat()}


def terminate_session(
    database: Session,
    session: ProctoringSession,
    *,
    reason: str | None = None,
    status: SessionStatus = SessionStatus.TERMINATED,
) -> ProctoringSession:
    """End a session on request. This is never triggered automatically by a rule."""

    if session.status != SessionStatus.ACTIVE:
        raise SessionNotActive(f"Session is already {session.status.value}.")
    session.status = status
    session.ended_at = utcnow()
    session.termination_reason = (reason or "Ended by the student.")[:255]
    database.commit()
    database.refresh(session)
    return session


def complete_session(database: Session, session: ProctoringSession) -> ProctoringSession:
    return terminate_session(
        database, session, reason="Session completed.", status=SessionStatus.COMPLETED
    )


def retentions_cleanup(
    database: Session,
    *,
    settings: ProctoringSettings | None = None,
) -> dict[str, int]:
    """Delete old non-active sessions and their events (cascade)."""

    from app.models.proctoring import FaceEnrollment, ProctoringEvent

    resolved = settings or get_proctoring_settings()
    now = utcnow()
    event_cutoff = now - timedelta(days=resolved.event_retention_days)
    session_cutoff = now - timedelta(days=resolved.session_retention_days)
    biometric_cutoff = now - timedelta(days=resolved.biometric_retention_days)

    expired_enrollments = list(
        database.scalars(
            select(FaceEnrollment).where(FaceEnrollment.enrolled_at < biometric_cutoff)
        )
    )
    for enrollment in expired_enrollments:
        database.delete(enrollment)

    old_events = list(
        database.scalars(select(ProctoringEvent).where(ProctoringEvent.occurred_at < event_cutoff))
    )
    for event in old_events:
        database.delete(event)

    old_sessions = list(
        database.scalars(
            select(ProctoringSession).where(
                ProctoringSession.status != SessionStatus.ACTIVE,
                ProctoringSession.started_at < session_cutoff,
            )
        )
    )
    for session in old_sessions:
        database.delete(session)

    database.commit()
    return {
        "biometric_enrollments_deleted": len(expired_enrollments),
        "events_deleted": len(old_events),
        "sessions_deleted": len(old_sessions),
    }

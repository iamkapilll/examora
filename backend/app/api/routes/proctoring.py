"""Student and administrator APIs for Phase 3 proctoring."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.dependencies.auth import Database, require_csrf
from app.dependencies.roles import AdminUser, StudentUser
from app.exams.realtime import publish_proctoring_event
from app.models.proctoring import (
    EventSeverity,
    ProctoringEvent,
    ProctoringSession,
    ReviewStatus,
    SessionStatus,
)
from app.models.user import User
from app.proctoring.audio import AudioAnalysisError, analyze_audio_level
from app.proctoring.browser import (
    BrowserEventError,
    normalize_audio_event,
    normalize_browser_event,
)
from app.proctoring.config import get_proctoring_settings
from app.proctoring.enrollment import (
    ConsentRequiredError,
    EnrollmentError,
    EnrollmentUnavailableError,
    delete_enrollment,
    enroll_face,
    get_consent,
    get_enrollment,
    grant_consent,
    withdraw_consent,
)
from app.proctoring.events import create_observation, list_events, review_event, serialize_event
from app.proctoring.rules import catalog as rules_catalog
from app.proctoring.service import analyze_frame
from app.proctoring.sessions import (
    ConsentRequiredForSession,
    FrameLimitReached,
    FrameRateLimited,
    SessionError,
    SessionNotActive,
    as_utc,
    complete_session,
    create_session,
    expire_stale_sessions,
    get_session_for_user,
    list_sessions_for_user,
    require_active,
    retentions_cleanup,
    serialize_session,
    terminate_session,
)
from app.schemas.proctoring import (
    AdminSessionListResponse,
    AudioObservationRequest,
    BrowserObservationRequest,
    ConsentRequest,
    ConsentResponse,
    EnrollmentRequest,
    EnrollmentStatusResponse,
    EventListResponse,
    FrameAnalysisRequest,
    ReviewRequest,
    SessionCreateRequest,
    SessionListResponse,
    SessionResponse,
)

router = APIRouter(prefix="/proctoring", tags=["proctoring"])
admin_router = APIRouter(prefix="/admin/proctoring", tags=["proctoring review"])

_RATE_LOCK = threading.Lock()
_RATE_HITS: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def _rate_limit(user: User, action: str, *, limit: int, window: int = 60) -> None:
    """Small per-process guard in addition to persisted session frame limits."""

    now = time.monotonic()
    key = (str(user.id), action)
    with _RATE_LOCK:
        hits = _RATE_HITS[key]
        while hits and now - hits[0] > window:
            hits.popleft()
        if len(hits) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please wait before trying again.",
                headers={"Retry-After": str(max(1, window - int(now - hits[0])))},
            )
        hits.append(now)
        # Bound stale account keys during long-running processes.
        if len(_RATE_HITS) > 5000:
            for stale_key in [key for key, values in _RATE_HITS.items() if not values]:
                _RATE_HITS.pop(stale_key, None)


def _owned_session(database: Database, user: User, session_id: UUID) -> ProctoringSession:
    session = get_session_for_user(database, user.id, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Proctoring session not found.")
    return session


def _queue_attempt_observation(
    background: BackgroundTasks,
    database: Database,
    session: ProctoringSession,
    event: dict | None,
) -> None:
    if event is None or session.exam_attempt_id is None:
        return
    from app.models.examination import ExaminationAttempt

    attempt = database.get(ExaminationAttempt, session.exam_attempt_id)
    if attempt is not None:
        background.add_task(
            publish_proctoring_event, attempt.examination_id, attempt.id, event
        )


def _consent_response(consent) -> ConsentResponse:
    current_policy = get_proctoring_settings().consent_policy_version
    return ConsentResponse(
        granted=bool(
            consent
            and consent.is_granted
            and consent.withdrawn_at is None
            and consent.policy_version == current_policy
        ),
        policy_version=consent.policy_version if consent else None,
        granted_at=consent.granted_at if consent else None,
        withdrawn_at=consent.withdrawn_at if consent else None,
    )


@router.get("/consent", response_model=ConsentResponse)
def consent_status(user: StudentUser, database: Database) -> ConsentResponse:
    return _consent_response(get_consent(database, user.id))


@router.post("/consent", response_model=ConsentResponse, dependencies=[Depends(require_csrf)])
def set_consent(
    body: ConsentRequest,
    user: StudentUser,
    database: Database,
) -> ConsentResponse:
    _rate_limit(user, "consent", limit=10)
    if body.granted:
        configured_policy = get_proctoring_settings().consent_policy_version
        if body.policy_version is not None and body.policy_version != configured_policy:
            raise HTTPException(
                status_code=409,
                detail="The consent policy has changed. Review the current policy and try again.",
            )
        consent = grant_consent(database, user, policy_version=configured_policy)
    else:
        withdraw_consent(database, user.id, delete_enrollment=True)
        consent = get_consent(database, user.id)
    return _consent_response(consent)


@router.get("/enrollment", response_model=EnrollmentStatusResponse)
def enrollment_status(user: StudentUser, database: Database) -> EnrollmentStatusResponse:
    enrollment = get_enrollment(database, user.id)
    if enrollment is None:
        return EnrollmentStatusResponse(enrolled=False)
    return EnrollmentStatusResponse(
        enrolled=enrollment.status.value == "active",
        backend=enrollment.embedding_backend,
        model=enrollment.embedding_model,
        dimension=enrollment.embedding_dimension,
        sample_count=enrollment.sample_count,
        quality_score=enrollment.quality_score,
        enrolled_at=enrollment.enrolled_at,
    )


@router.post("/enrollment", dependencies=[Depends(require_csrf)])
def enroll(
    body: EnrollmentRequest,
    user: StudentUser,
    database: Database,
) -> dict:
    _rate_limit(user, "enrollment", limit=5)
    try:
        outcome = enroll_face(database, user, body.frames)
    except ConsentRequiredError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except EnrollmentUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except EnrollmentError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return outcome.to_dict()


@router.delete(
    "/enrollment",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(require_csrf)],
)
def remove_enrollment(user: StudentUser, database: Database) -> Response:
    _rate_limit(user, "enrollment-delete", limit=10)
    delete_enrollment(database, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/rules")
def get_rules(_user: StudentUser) -> dict:
    return {"rules": rules_catalog(), "automatic_penalties": False, "automatic_termination": False}


@router.post(
    "/sessions",
    response_model=SessionResponse,
    status_code=201,
    dependencies=[Depends(require_csrf)],
)
def start_session(
    body: SessionCreateRequest,
    user: StudentUser,
    database: Database,
) -> SessionResponse:
    _rate_limit(user, "session-create", limit=5)
    try:
        session = create_session(
            database, user, label=body.label, client_metadata=body.client_metadata
        )
    except ConsentRequiredForSession as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except SessionError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except IntegrityError as error:
        database.rollback()
        raise HTTPException(
            status_code=409,
            detail="An active proctoring session already exists for this student.",
        ) from error
    return SessionResponse.model_validate(
        {**serialize_session(session), "user_id": session.user_id}
    )


@router.get("/sessions", response_model=SessionListResponse)
def student_sessions(
    user: StudentUser,
    database: Database,
    limit: int = Query(default=50, ge=1, le=100),
) -> SessionListResponse:
    rows = list_sessions_for_user(database, user.id, limit=limit)
    return SessionListResponse(
        sessions=[
            SessionResponse.model_validate({**serialize_session(row), "user_id": row.user_id})
            for row in rows
        ],
        total=len(rows),
    )


@router.get("/sessions/{session_id}", response_model=SessionResponse)
def student_session_detail(
    session_id: UUID,
    user: StudentUser,
    database: Database,
) -> SessionResponse:
    session = _owned_session(database, user, session_id)
    return SessionResponse.model_validate(
        {**serialize_session(session), "user_id": session.user_id}
    )


@router.get("/sessions/{session_id}/events", response_model=EventListResponse)
def student_session_events(
    session_id: UUID,
    user: StudentUser,
    database: Database,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> EventListResponse:
    session = _owned_session(database, user, session_id)
    rows, total = list_events(database, session_id=session.id, limit=limit, offset=offset)
    return EventListResponse(events=[serialize_event(row) for row in rows], total=total)


@router.post("/sessions/{session_id}/frames", dependencies=[Depends(require_csrf)])
def analyze_webcam_frame(
    session_id: UUID,
    body: FrameAnalysisRequest,
    user: StudentUser,
    database: Database,
    background: BackgroundTasks,
) -> dict:
    _rate_limit(user, "frames", limit=150)
    session = _owned_session(database, user, session_id)
    try:
        require_active(session)
        result = analyze_frame(database, session, user, body.frame)
        database.commit()
        for event in result["events"]:
            _queue_attempt_observation(background, database, session, event)
        return result
    except (FrameLimitReached, FrameRateLimited, SessionNotActive) as error:
        database.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        database.rollback()
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/sessions/{session_id}/events/browser", dependencies=[Depends(require_csrf)])
def browser_observation(
    session_id: UUID,
    body: BrowserObservationRequest,
    user: StudentUser,
    database: Database,
    background: BackgroundTasks,
) -> dict:
    _rate_limit(user, "browser-events", limit=120)
    session = _owned_session(database, user, session_id)
    try:
        require_active(session)
        observation = normalize_browser_event(
            body.event_type,
            occurred_at=body.occurred_at,
            duration_seconds=body.duration_seconds,
            confidence=body.confidence,
            details=body.details,
        )
        event = create_observation(
            database,
            session,
            observation.event_type,
            occurred_at=observation.occurred_at,
            duration_seconds=observation.duration_seconds,
            confidence=observation.confidence,
            details=observation.details,
        )
        serialized_event = serialize_event(event) if event else None
        database.commit()
        _queue_attempt_observation(background, database, session, serialized_event)
        return {
            "accepted": True,
            "event": serialized_event,
            "observation": observation.to_dict(),
        }
    except (BrowserEventError, SessionNotActive) as error:
        database.rollback()
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/sessions/{session_id}/events/audio", dependencies=[Depends(require_csrf)])
def audio_observation(
    session_id: UUID,
    body: AudioObservationRequest,
    user: StudentUser,
    database: Database,
    background: BackgroundTasks,
) -> dict:
    _rate_limit(user, "audio-events", limit=30)
    session = _owned_session(database, user, session_id)
    try:
        require_active(session)
        if body.event_type in {"microphone_unavailable", "microphone_disconnected"}:
            observation = normalize_audio_event(
                event_type=body.event_type,
                occurred_at=body.occurred_at,
                duration_seconds=body.duration_seconds,
                details=body.details,
            )
            event = create_observation(
                database,
                session,
                observation.event_type,
                occurred_at=observation.occurred_at,
                duration_seconds=observation.duration_seconds,
                confidence=observation.confidence,
                details=observation.details,
            )
            serialized_event = serialize_event(event) if event else None
            database.commit()
            _queue_attempt_observation(background, database, session, serialized_event)
            return {"event": serialized_event}
        analysis = analyze_audio_level(body.rms, body.peak, body.duration_seconds)
        if analysis.sustained:
            observation = normalize_audio_event(
                event_type=body.event_type,
                occurred_at=body.occurred_at,
                duration_seconds=analysis.duration_seconds,
                confidence=min(
                    1.0, body.rms / max(get_proctoring_settings().audio_rms_threshold, 0.001)
                ),
                details={**body.details, "rms": analysis.rms, "peak": analysis.peak},
            )
            event = create_observation(
                database,
                session,
                observation.event_type,
                occurred_at=observation.occurred_at,
                duration_seconds=observation.duration_seconds,
                confidence=observation.confidence,
                details=observation.details,
            )
        else:
            event = None
        serialized_event = serialize_event(event) if event else None
        database.commit()
        _queue_attempt_observation(background, database, session, serialized_event)
        return {"analysis": analysis.to_dict(), "event": serialized_event}
    except (AudioAnalysisError, BrowserEventError, SessionNotActive) as error:
        database.rollback()
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post(
    "/sessions/{session_id}/complete",
    response_model=SessionResponse,
    dependencies=[Depends(require_csrf)],
)
def end_session(
    session_id: UUID,
    user: StudentUser,
    database: Database,
) -> SessionResponse:
    session = _owned_session(database, user, session_id)
    try:
        complete_session(database, session)
    except SessionNotActive as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return SessionResponse.model_validate(
        {**serialize_session(session), "user_id": session.user_id}
    )


@router.post(
    "/sessions/{session_id}/terminate",
    response_model=SessionResponse,
    dependencies=[Depends(require_csrf)],
)
def terminate_student_session(
    session_id: UUID,
    user: StudentUser,
    database: Database,
) -> SessionResponse:
    session = _owned_session(database, user, session_id)
    try:
        terminate_session(database, session, reason="Ended by the student.")
    except SessionNotActive as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return SessionResponse.model_validate(
        {**serialize_session(session), "user_id": session.user_id}
    )


@admin_router.get("/sessions", response_model=AdminSessionListResponse)
def admin_sessions(
    _admin: AdminUser,
    database: Database,
    session_status: Annotated[SessionStatus | None, Query(alias="status")] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AdminSessionListResponse:
    expire_stale_sessions(database)
    query = select(ProctoringSession, User).join(User, User.id == ProctoringSession.user_id)
    count_query = select(func.count()).select_from(ProctoringSession)
    if session_status is not None:
        query = query.where(ProctoringSession.status == session_status)
        count_query = count_query.where(ProctoringSession.status == session_status)
    total = int(database.scalar(count_query) or 0)
    rows = database.execute(
        query.order_by(ProctoringSession.started_at.desc()).offset(offset).limit(limit)
    ).all()
    summaries = []
    for session, student in rows:
        pending_count = int(
            database.scalar(
                select(func.count())
                .select_from(ProctoringEvent)
                .where(
                    ProctoringEvent.session_id == session.id,
                    ProctoringEvent.review_status == ReviewStatus.PENDING,
                )
            )
            or 0
        )
        summaries.append(
            {
                "id": session.id,
                "user_id": session.user_id,
                "student_name": student.full_name,
                "student_email": student.email,
                "label": session.label,
                "status": session.status.value,
                "started_at": as_utc(session.started_at),
                "ended_at": as_utc(session.ended_at),
                "frame_count": session.frame_count,
                "event_count": session.event_count,
                "pending_review_count": pending_count,
            }
        )
    return AdminSessionListResponse(sessions=summaries, total=total)


@admin_router.get("/sessions/{session_id}")
def admin_session_detail(
    session_id: UUID,
    _admin: AdminUser,
    database: Database,
) -> dict:
    expire_stale_sessions(database)
    row = database.execute(
        select(ProctoringSession, User)
        .join(User, User.id == ProctoringSession.user_id)
        .where(ProctoringSession.id == session_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Proctoring session not found.")
    session, student = row
    events, event_total = list_events(database, session_id=session.id, limit=200)
    return {
        "session": {**serialize_session(session), "user_id": str(session.user_id)},
        "student": {"id": str(student.id), "name": student.full_name, "email": student.email},
        "events": [serialize_event(event) for event in events],
        "event_total": event_total,
    }


@admin_router.get("/events", response_model=EventListResponse)
def admin_events(
    _admin: AdminUser,
    database: Database,
    review_status: Annotated[ReviewStatus | None, Query(alias="status")] = None,
    category: str | None = Query(default=None, min_length=1, max_length=32),
    severity: EventSeverity | None = None,
    session_id: UUID | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> EventListResponse:
    rows, total = list_events(
        database,
        session_id=session_id,
        review_status=review_status,
        category=category,
        severity=severity,
        limit=limit,
        offset=offset,
    )
    return EventListResponse(events=[serialize_event(row) for row in rows], total=total)


@admin_router.patch("/events/{event_id}/review", dependencies=[Depends(require_csrf)])
def update_event_review(
    event_id: UUID,
    body: ReviewRequest,
    admin: AdminUser,
    database: Database,
) -> dict:
    event = database.get(ProctoringEvent, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Proctoring event not found.")
    updated = review_event(database, event, admin, review_status=body.status, notes=body.notes)
    return serialize_event(updated)


@admin_router.get("/rules")
def admin_rule_catalog(_admin: AdminUser) -> dict:
    return {"rules": rules_catalog(), "automatic_penalties": False, "automatic_termination": False}


@admin_router.post("/retention/cleanup", dependencies=[Depends(require_csrf)])
def cleanup_expired_data(_admin: AdminUser, database: Database) -> dict[str, int]:
    """Apply the documented retention periods to templates, events, and sessions."""

    return retentions_cleanup(database)

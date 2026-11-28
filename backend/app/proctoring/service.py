"""Orchestrate in-memory frame analysis and persist neutral observations."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models.proctoring import ProctoringSession
from app.models.user import User
from app.proctoring.config import ProctoringSettings, get_proctoring_settings
from app.proctoring.detection import detect_faces
from app.proctoring.events import create_observation, serialize_event
from app.proctoring.frame import decode_frame
from app.proctoring.gaze import estimate_gaze
from app.proctoring.head_pose import estimate_head_pose
from app.proctoring.landmarks import get_landmarker_service
from app.proctoring.sessions import record_frame_received
from app.proctoring.verification import verify_student_identity


def _duration(session: ProctoringSession, key: str, active: bool, now: datetime) -> float:
    details = dict(session.details or {})
    since = dict(details.get("signal_since") or {})
    if not active:
        since.pop(key, None)
        details["signal_since"] = since
        session.details = details
        return 0.0
    raw_start = since.get(key)
    try:
        started = datetime.fromisoformat(str(raw_start).replace("Z", "+00:00"))
        if started.tzinfo is None:
            started = started.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        started = now
        since[key] = now.isoformat()
    details["signal_since"] = since
    session.details = details
    return max(0.0, (now - started).total_seconds())


def analyze_frame(
    database: Session,
    session: ProctoringSession,
    user: User,
    frame_data: str,
    *,
    settings: ProctoringSettings | None = None,
) -> dict[str, Any]:
    """Analyze one sampled frame. Image bytes and embeddings remain in memory."""

    resolved = settings or get_proctoring_settings()
    frame = decode_frame(frame_data, settings=resolved)
    record_frame_received(session, settings=resolved)
    now = datetime.now(UTC)
    # Monitoring pose and gaze are useful even when a frame would not meet the
    # stricter face-crop quality bar required to enroll an identity template.
    detection = detect_faces(frame.image, settings=resolved, require_quality=False)
    events = []

    event = None
    if detection.status == "no_face":
        duration = _duration(session, "face_absent", True, now)
        event = create_observation(
            database,
            session,
            "face_absent",
            occurred_at=now,
            duration_seconds=duration,
            details={"face_count": 0},
            settings=resolved,
        )
    else:
        _duration(session, "face_absent", False, now)
    if detection.status == "multiple_faces":
        event = (
            create_observation(
                database,
                session,
                "multiple_faces",
                occurred_at=now,
                duration_seconds=0.0,
                confidence=1.0,
                details={"face_count": len(detection.faces)},
                settings=resolved,
            )
            or event
        )
    if detection.status == "poor_quality":
        duration = _duration(session, "poor_frame_quality", True, now)
        quality = detection.quality
        face = detection.faces[0] if detection.faces else None
        event = (
            create_observation(
                database,
                session,
                "poor_frame_quality",
                occurred_at=now,
                duration_seconds=duration,
                details={
                    "quality_reason": detection.reasons[0] if detection.reasons else "poor_quality",
                    "blur_score": quality.blur_score if quality else None,
                    "brightness": quality.brightness if quality else None,
                    "face_width": face.width if face else None,
                    "face_height": face.height if face else None,
                },
                settings=resolved,
            )
            or event
        )
    else:
        _duration(session, "poor_frame_quality", False, now)
    if not detection.available:
        event = (
            create_observation(
                database,
                session,
                "face_detector_unavailable",
                occurred_at=now,
                details={"status": detection.status},
                settings=resolved,
            )
            or event
        )

    landmarks = None
    pose = None
    gaze = None
    identity = None
    if detection.status == "single_face":
        landmarks = get_landmarker_service(resolved).detect(frame.image)
        pose = estimate_head_pose(landmarks, settings=resolved)
        gaze = estimate_gaze(landmarks, settings=resolved)
        if not landmarks.available:
            event = (
                create_observation(
                    database,
                    session,
                    "landmarker_unavailable",
                    occurred_at=now,
                    details={"status": landmarks.status},
                    settings=resolved,
                )
                or event
            )
        if pose.status == "unusual":
            duration = _duration(session, "head_pose_unusual", True, now)
            event = (
                create_observation(
                    database,
                    session,
                    "head_pose_unusual",
                    occurred_at=now,
                    duration_seconds=duration,
                    confidence=pose.confidence,
                    details={"yaw": pose.yaw, "pitch": pose.pitch, "roll": pose.roll},
                    settings=resolved,
                )
                or event
            )
        else:
            _duration(session, "head_pose_unusual", False, now)
        if gaze.available and gaze.direction not in {"forward", "uncertain", "unavailable"}:
            duration = _duration(session, "gaze_away", True, now)
            event = (
                create_observation(
                    database,
                    session,
                    "gaze_away",
                    occurred_at=now,
                    duration_seconds=duration,
                    confidence=gaze.confidence,
                    details={"direction": gaze.direction},
                    settings=resolved,
                )
                or event
            )
        else:
            _duration(session, "gaze_away", False, now)
        identity = verify_student_identity(database, user.id, frame.image, settings=resolved)
        if identity.status in {"rejected", "inconclusive"}:
            identity_event = create_observation(
                database,
                session,
                "identity_rejected" if identity.status == "rejected" else "identity_inconclusive",
                occurred_at=now,
                details={"status": identity.status, "reason": identity.reason},
                settings=resolved,
            )
            if identity_event:
                events.append(identity_event)
    else:
        _duration(session, "head_pose_unusual", False, now)
        _duration(session, "gaze_away", False, now)

    if event is not None:
        events.append(event)
    # One frame can trigger distinct simultaneous observations; avoid duplicates.
    unique = {item.id: item for item in events}
    return {
        "frame": {
            "width": frame.width,
            "height": frame.height,
            "size_bytes": frame.size_bytes,
            "content_type": frame.content_type,
        },
        "detection": detection.to_dict(),
        "landmarks": landmarks.to_dict()
        if landmarks
        else {"available": False, "status": "not_run", "reasons": ["A single face is required."]},
        "head_pose": pose.to_dict() if pose else {"available": False, "status": "not_run"},
        "gaze": gaze.to_dict() if gaze else {"available": False, "direction": "unavailable"},
        "identity": identity.to_dict()
        if identity
        else {
            "status": "not_run",
            "available": False,
            "operational": resolved.operational_verification_enabled,
        },
        "events": [serialize_event(item) for item in unique.values()],
    }

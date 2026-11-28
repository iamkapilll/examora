from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta

import cv2
import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.ml.embeddings import SyntheticEmbeddingExtractor
from app.ml.types import FaceBox, QualityReport
from app.models.proctoring import (
    BiometricConsent,
    EnrollmentStatus,
    EventSeverity,
    FaceEnrollment,
    ProctoringEvent,
    ProctoringSession,
    ReviewStatus,
    SessionStatus,
)
from app.models.user import User, UserRole
from app.proctoring.audio import AudioAnalysisError, analyze_audio_level
from app.proctoring.browser import BrowserEventError, normalize_browser_event
from app.proctoring.config import ProctoringSettings, get_proctoring_settings
from app.proctoring.crypto import BiometricCipher, BiometricCipherError
from app.proctoring.detection import FaceDetectionResult, detect_faces
from app.proctoring.enrollment import (
    EnrollmentUnavailableError,
    has_active_consent,
    real_sface_extractor,
)
from app.proctoring.events import create_observation, review_event
from app.proctoring.frame import FrameValidationError, decode_frame
from app.proctoring.gaze import estimate_gaze
from app.proctoring.head_pose import estimate_head_pose
from app.proctoring.landmarks import FaceLandmarkerService, LandmarkResult
from app.proctoring.rules import evaluate_event
from app.proctoring.service import analyze_frame
from app.proctoring.sessions import (
    FrameRateLimited,
    expire_stale_sessions,
    record_frame_received,
    retentions_cleanup,
)
from app.proctoring.verification import verify_student_identity


def png_data(image: np.ndarray) -> str:
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    return base64.b64encode(encoded.tobytes()).decode("ascii")


def add_student(database_session) -> User:
    user = User(
        full_name="Test Student",
        email="phase3@example.com",
        hashed_password="unused-test-hash",
        role=UserRole.STUDENT,
    )
    database_session.add(user)
    database_session.commit()
    return user


def add_active_session(database_session, user: User) -> ProctoringSession:
    session = ProctoringSession(
        user_id=user.id,
        status=SessionStatus.ACTIVE,
        label="Synthetic test session",
        started_at=datetime.now(UTC),
        frame_count=0,
        event_count=0,
        details={},
    )
    database_session.add(session)
    database_session.commit()
    return session


def test_verification_is_disabled_by_default():
    assert get_proctoring_settings().operational_verification_enabled is False
    assert get_proctoring_settings().effective_yunet_path.name == "yunet.onnx"


def test_frame_validation_accepts_png_and_rejects_invalid_payload():
    image = np.random.default_rng(7).integers(0, 256, (160, 200, 3), dtype=np.uint8)
    decoded = decode_frame(png_data(image))
    assert decoded.image.shape == image.shape
    assert decoded.content_type == "image/png"
    assert not hasattr(decoded, "sha256")

    with pytest.raises(FrameValidationError, match="base64"):
        decode_frame("not base64")
    with pytest.raises(FrameValidationError, match="minimum"):
        decode_frame(png_data(np.zeros((40, 40, 3), dtype=np.uint8)))
    with pytest.raises(FrameValidationError, match="limit"):
        decode_frame(png_data(image), settings=ProctoringSettings(max_frame_bytes=1024))


def test_enrollment_rejects_synthetic_embeddings():
    with pytest.raises(EnrollmentUnavailableError, match="128-dimensional SFace"):
        real_sface_extractor(extractor=SyntheticEmbeddingExtractor())


def test_enrollment_requires_consent_before_processing_frames(database_session):
    from app.proctoring.enrollment import ConsentRequiredError, enroll_face

    user = add_student(database_session)
    with pytest.raises(ConsentRequiredError):
        enroll_face(database_session, user, ["invalid-frame"])


def test_outdated_consent_policy_is_not_active(database_session):
    user = add_student(database_session)
    database_session.add(
        BiometricConsent(
            user_id=user.id,
            policy_version="2025-01",
            purpose="outdated policy",
            is_granted=True,
            granted_at=datetime.now(UTC),
        )
    )
    database_session.commit()
    assert not has_active_consent(
        database_session, user.id, ProctoringSettings(consent_policy_version="2026-11")
    )


def test_verification_requires_explicit_calibration_approval(database_session):
    user = add_student(database_session)
    image = np.zeros((160, 160, 3), dtype=np.uint8)
    result = verify_student_identity(
        database_session,
        user.id,
        image,
        settings=ProctoringSettings(
            operational_verification_enabled=True,
            verification_calibration_approved=False,
        ),
    )
    assert result.status == "unavailable"
    assert not result.available
    assert not result.operational
    assert "approved" in result.reason


def test_biometric_cipher_round_trip_and_tamper_detection():
    cipher = BiometricCipher.from_material("test-key-material-that-is-not-a-secret")
    payload = {"vectors": [[0.25, 0.75]], "subject_id": "student-1"}
    encrypted = cipher.encrypt(payload)
    assert cipher.decrypt(encrypted) == payload
    cipher.verify_digest(payload, cipher.digest(payload))
    with pytest.raises(BiometricCipherError):
        cipher.decrypt(encrypted[:-1] + ("A" if encrypted[-1] != "A" else "B"))
    with pytest.raises(BiometricCipherError, match="integrity"):
        cipher.verify_digest({"subject_id": "student-2"}, cipher.digest(payload))


def test_audio_metrics_are_normalized_and_classified():
    quiet = analyze_audio_level(0.01, 0.02, 4.0)
    assert quiet.level == "quiet"
    assert not quiet.sustained
    noisy = analyze_audio_level(0.2, 0.5, 4.0)
    assert noisy.threshold_exceeded and noisy.sustained
    assert "sustained" in " ".join(noisy.reasons)
    with pytest.raises(AudioAnalysisError):
        analyze_audio_level(float("nan"), 0.1, 1.0)
    with pytest.raises(AudioAnalysisError):
        analyze_audio_level(0.1, 0.1, 90.0)


def test_browser_events_are_allowlisted_and_details_are_bounded():
    event = normalize_browser_event(
        "tab_hidden",
        details={"reason": "background", "nested": {"private": True}, "large": "x" * 900},
    )
    assert event.category == "browser"
    assert event.severity == EventSeverity.LOW
    assert event.requires_review is False
    assert event.details == {"reason": "background", "large": "x" * 500}
    with pytest.raises(BrowserEventError, match="Unsupported"):
        normalize_browser_event("unknown_event")
    with pytest.raises(BrowserEventError, match="future"):
        normalize_browser_event(
            "tab_hidden", occurred_at=(datetime.now(UTC) + timedelta(days=1)).isoformat()
        )
    with pytest.raises(BrowserEventError, match="confidence"):
        normalize_browser_event("tab_hidden", confidence=float("nan"))


def test_rule_engine_applies_duration_cooldown_and_review_policy():
    now = datetime.now(UTC)
    too_short = evaluate_event("head_pose_unusual", occurred_at=now, duration_seconds=0.5)
    assert not too_short.emitted
    assert "below" in too_short.reasons[0]
    eligible = evaluate_event("multiple_faces", occurred_at=now, duration_seconds=0, confidence=0.9)
    assert eligible.emitted
    assert eligible.requires_review
    repeated = evaluate_event(
        "multiple_faces",
        occurred_at=now + timedelta(seconds=1),
        previous_occurred_at=now,
    )
    assert not repeated.emitted
    short_quality_issue = evaluate_event(
        "poor_frame_quality", occurred_at=now, duration_seconds=1.9
    )
    sustained_quality_issue = evaluate_event(
        "poor_frame_quality", occurred_at=now, duration_seconds=2.1
    )
    assert not short_quality_issue.emitted
    assert sustained_quality_issue.emitted
    assert sustained_quality_issue.duration_seconds == 2.1


def test_landmarker_missing_model_returns_explicit_unavailable_state(tmp_path):
    settings = ProctoringSettings(landmarker_model_path=tmp_path / "missing.task")
    result = FaceLandmarkerService(settings).detect(np.zeros((160, 160, 3), dtype=np.uint8))
    assert result.status == "unavailable"
    assert not result.available
    pose = estimate_head_pose(result, settings=settings)
    gaze = estimate_gaze(result, settings=settings)
    assert pose.status == "unavailable"
    assert gaze.direction == "unavailable"


def test_yunet_missing_model_is_not_silently_replaced():
    image = np.zeros((160, 160, 3), dtype=np.uint8)
    result = detect_faces(image, settings=ProctoringSettings(yunet_model_path="missing.onnx"))
    assert result.status == "unavailable"
    assert not result.available
    assert result.faces == ()


def test_monitoring_uses_face_crop_and_reports_threshold_diagnostics(tmp_path, monkeypatch):
    model = tmp_path / "yunet.onnx"
    model.write_bytes(b"test model placeholder")
    monkeypatch.setattr(
        "app.proctoring.detection.detect_faces_yunet",
        lambda image, path, **kwargs: [FaceBox(70, 70, 100, 100)],
    )
    image = np.full((240, 240, 3), 180, dtype=np.uint8)
    image[70:170, 70:170] = 20
    settings = ProctoringSettings(yunet_model_path=model)

    monitoring = detect_faces(image, settings=settings, require_quality=False)
    enrollment = detect_faces(image, settings=settings, require_quality=True)

    assert monitoring.status == "single_face"
    assert monitoring.quality is not None and monitoring.quality.width == 100
    assert monitoring.quality.brightness == 20
    assert monitoring.frame_quality is not None and monitoring.frame_quality.width == 240
    assert monitoring.details["quality_gate_applied"] is False
    assert monitoring.details["quality_thresholds"]["min_blur_score"] == settings.min_blur_score
    assert monitoring.details["face_dimensions"] == {"width": 100, "height": 100}
    assert enrollment.status == "poor_quality"
    assert "too dark" in " ".join(enrollment.reasons)
    assert enrollment.details["rejection_reason"] == "; ".join(enrollment.reasons)

    monkeypatch.setattr(
        "app.proctoring.detection.detect_faces_yunet",
        lambda image, path, **kwargs: [FaceBox(70, 70, 20, 20)],
    )
    too_small = detect_faces(image, settings=settings, require_quality=False)
    assert too_small.status == "poor_quality"
    assert "0.7% of the frame; minimum 3.0%" in too_small.details["rejection_reason"]


def test_frame_analysis_records_only_neutral_model_unavailable_observation(database_session):
    user = add_student(database_session)
    session = add_active_session(database_session, user)
    settings = ProctoringSettings(yunet_model_path="missing.onnx")
    result = analyze_frame(
        database_session,
        session,
        user,
        png_data(np.zeros((160, 160, 3), dtype=np.uint8)),
        settings=settings,
    )
    assert result["detection"]["status"] == "unavailable"
    assert result["identity"]["status"] == "not_run"
    assert result["events"][0]["event_type"] == "face_detector_unavailable"
    assert session.frame_count == 1
    assert (
        database_session.scalar(select(ProctoringEvent)).event_type == "face_detector_unavailable"
    )


def test_monitoring_runs_pose_pipeline_when_enrollment_quality_would_fail(
    database_session, monkeypatch
):
    user = add_student(database_session)
    session = add_active_session(database_session, user)
    quality = QualityReport(
        width=100,
        height=100,
        blur_score=5,
        brightness=20,
        contrast=3,
        is_acceptable=False,
        reasons=("Image appears blurry.", "Image is too dark."),
    )
    called_with_quality_mode = []

    def detect(image, *, settings, require_quality):
        called_with_quality_mode.append(require_quality)
        return FaceDetectionResult(
            status="single_face",
            available=True,
            faces=(FaceBox(30, 30, 100, 100),),
            quality=quality,
            face_ratio=0.1,
        )

    class MissingLandmarker:
        def detect(self, image):
            return LandmarkResult(
                available=False,
                status="unavailable",
                image_width=image.shape[1],
                image_height=image.shape[0],
                reasons=("The MediaPipe model is not installed.",),
            )

    monkeypatch.setattr("app.proctoring.service.detect_faces", detect)
    monkeypatch.setattr(
        "app.proctoring.service.get_landmarker_service", lambda settings: MissingLandmarker()
    )
    result = analyze_frame(
        database_session,
        session,
        user,
        png_data(np.full((240, 240, 3), 120, dtype=np.uint8)),
    )

    assert called_with_quality_mode == [False]
    assert result["detection"]["status"] == "single_face"
    assert result["head_pose"]["status"] == "unavailable"
    assert result["gaze"]["direction"] == "unavailable"
    assert "poor_frame_quality" not in {event["event_type"] for event in result["events"]}


def test_session_frame_interval_is_enforced(database_session):
    user = add_student(database_session)
    session = add_active_session(database_session, user)
    settings = ProctoringSettings(min_frame_interval_seconds=10)
    record_frame_received(session, settings=settings)
    with pytest.raises(FrameRateLimited, match="sampling interval"):
        record_frame_received(session, settings=settings)


def test_one_active_session_per_student_and_stale_session_expiry(database_session):
    user = add_student(database_session)
    first = add_active_session(database_session, user)
    duplicate = ProctoringSession(
        user_id=user.id,
        status=SessionStatus.ACTIVE,
        label="Duplicate active session",
        frame_count=0,
        event_count=0,
        details={},
    )
    database_session.add(duplicate)
    with pytest.raises(IntegrityError):
        database_session.commit()
    database_session.rollback()

    first.started_at = datetime.now(UTC) - timedelta(hours=3)
    database_session.commit()
    expired = expire_stale_sessions(
        database_session,
        settings=ProctoringSettings(session_max_duration_minutes=60),
        user_id=user.id,
    )
    assert expired == 1
    database_session.refresh(first)
    assert first.status == SessionStatus.EXPIRED
    assert first.ended_at is not None


def test_event_review_records_reviewer_and_note(database_session):
    user = add_student(database_session)
    admin = User(
        full_name="Review Admin",
        email="review@example.com",
        hashed_password="unused-test-hash",
        role=UserRole.ADMIN,
    )
    database_session.add(admin)
    database_session.commit()
    session = add_active_session(database_session, user)
    event = create_observation(
        database_session,
        session,
        "multiple_faces",
        details={"face_count": 2},
    )
    assert event is not None
    reviewed = review_event(
        database_session,
        event,
        admin,
        review_status=ReviewStatus.REVIEWED,
        notes="Checked the observation against the session context.",
    )
    assert reviewed.review_status == ReviewStatus.REVIEWED
    assert reviewed.reviewed_by == admin.id
    assert reviewed.review_notes.startswith("Checked")
    assert reviewed.reviewed_at is not None


def test_poor_quality_observations_require_sustain_and_respect_cooldown(database_session):
    user = add_student(database_session)
    session = add_active_session(database_session, user)
    settings = ProctoringSettings(quality_sustain_seconds=2)
    started = datetime.now(UTC)

    transient = create_observation(
        database_session,
        session,
        "poor_frame_quality",
        occurred_at=started,
        duration_seconds=1.2,
        settings=settings,
    )
    first = create_observation(
        database_session,
        session,
        "poor_frame_quality",
        occurred_at=started + timedelta(seconds=3),
        duration_seconds=3,
        settings=settings,
    )
    repeated_during_cooldown = create_observation(
        database_session,
        session,
        "poor_frame_quality",
        occurred_at=started + timedelta(seconds=10),
        duration_seconds=10,
        settings=settings,
    )
    repeated_after_cooldown = create_observation(
        database_session,
        session,
        "poor_frame_quality",
        occurred_at=started + timedelta(seconds=34),
        duration_seconds=34,
        settings=settings,
    )

    assert transient is None
    assert first is not None
    assert repeated_during_cooldown is None
    assert repeated_after_cooldown is not None


def test_retention_cleanup_removes_old_templates_events_and_closed_sessions(database_session):
    user = add_student(database_session)
    consent = BiometricConsent(
        user_id=user.id,
        policy_version="test",
        purpose="test",
        is_granted=True,
        granted_at=datetime.now(UTC) - timedelta(days=300),
    )
    database_session.add(consent)
    database_session.flush()
    old = datetime.now(UTC) - timedelta(days=200)
    enrollment = FaceEnrollment(
        user_id=user.id,
        consent_id=consent.id,
        status=EnrollmentStatus.ACTIVE,
        embedding_backend="sface",
        embedding_model="SFace",
        embedding_version="2021dec",
        embedding_dimension=128,
        sample_count=4,
        quality_score=0.8,
        template_ciphertext="encrypted-test-value",
        template_sha256="0" * 64,
        enrolled_at=old,
        details={"raw_images_stored": False},
    )
    database_session.add(enrollment)
    database_session.flush()
    session = ProctoringSession(
        user_id=user.id,
        enrollment_id=enrollment.id,
        status=SessionStatus.COMPLETED,
        label="Old session",
        started_at=old,
        ended_at=old,
        frame_count=0,
        event_count=1,
        details={},
    )
    database_session.add(session)
    database_session.flush()
    event = ProctoringEvent(
        session_id=session.id,
        user_id=user.id,
        event_type="tab_hidden",
        category="browser",
        severity=EventSeverity.LOW,
        occurred_at=old,
        review_status=ReviewStatus.PENDING,
        details={},
    )
    database_session.add(event)
    database_session.commit()

    deleted = retentions_cleanup(
        database_session,
        settings=ProctoringSettings(
            biometric_retention_days=90,
            event_retention_days=30,
            session_retention_days=60,
        ),
    )
    assert deleted == {
        "biometric_enrollments_deleted": 1,
        "events_deleted": 1,
        "sessions_deleted": 1,
    }
    assert database_session.scalar(select(FaceEnrollment)) is None
    assert database_session.scalar(select(ProctoringEvent)) is None
    assert database_session.scalar(select(ProctoringSession)) is None

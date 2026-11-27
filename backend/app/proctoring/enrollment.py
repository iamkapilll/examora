"""Consent-based real-SFace enrollment.

Synthetic descriptors are refused at this boundary. Raw frames are decoded in
memory and discarded; only encrypted 128-D derived embeddings are persisted.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ml.embeddings import (
    BaseEmbeddingExtractor,
    EmbeddingError,
    SFaceEmbeddingExtractor,
    l2_normalize,
)
from app.ml.verification import EnrollmentTemplate
from app.models.proctoring import (
    BiometricConsent,
    EnrollmentStatus,
    FaceEnrollment,
    ProctoringSession,
    SessionStatus,
)
from app.models.user import User
from app.proctoring.config import ProctoringSettings, get_proctoring_settings
from app.proctoring.crypto import get_biometric_cipher
from app.proctoring.detection import FaceDetectionResult, detect_faces
from app.proctoring.frame import FrameValidationError, decode_frame


class EnrollmentError(ValueError):
    """Base class for enrollment failures."""


class ConsentRequiredError(EnrollmentError):
    """Raised when biometric consent is missing or withdrawn."""


class EnrollmentUnavailableError(EnrollmentError):
    """Raised when the real SFace backend is not installed."""


class EnrollmentValidationError(EnrollmentError):
    """Raised when too few samples pass quality and single-face checks."""


@dataclass(frozen=True)
class SampleOutcome:
    index: int
    accepted: bool
    quality_score: float = 0.0
    face_status: str = "unknown"
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "accepted": self.accepted,
            "quality_score": round(self.quality_score, 4),
            "face_status": self.face_status,
            "reasons": list(self.reasons),
        }


@dataclass
class EnrollmentOutcome:
    enrollment: FaceEnrollment
    accepted: int
    outcomes: list[SampleOutcome] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enrolled": True,
            "sample_count": self.enrollment.sample_count,
            "accepted_samples": self.accepted,
            "quality_score": round(self.enrollment.quality_score, 4),
            "embedding_backend": self.enrollment.embedding_backend,
            "embedding_model": self.enrollment.embedding_model,
            "embedding_dimension": self.enrollment.embedding_dimension,
            "enrolled_at": self.enrollment.enrolled_at.isoformat(),
            "samples": [outcome.to_dict() for outcome in self.outcomes],
        }


def utcnow() -> datetime:
    return datetime.now(UTC)


def get_consent(database: Session, user_id: UUID) -> BiometricConsent | None:
    return database.scalar(select(BiometricConsent).where(BiometricConsent.user_id == user_id))


def has_active_consent(
    database: Session,
    user_id: UUID,
    settings: ProctoringSettings | None = None,
) -> bool:
    resolved = settings or get_proctoring_settings()
    consent = get_consent(database, user_id)
    return bool(
        consent
        and consent.is_granted
        and consent.withdrawn_at is None
        and consent.policy_version == resolved.consent_policy_version
    )


def grant_consent(
    database: Session,
    user: User,
    *,
    policy_version: str | None = None,
    settings: ProctoringSettings | None = None,
) -> BiometricConsent:
    resolved = settings or get_proctoring_settings()
    consent = get_consent(database, user.id)
    now = utcnow()
    if consent is None:
        consent = BiometricConsent(
            user_id=user.id,
            policy_version=policy_version or resolved.consent_policy_version,
            is_granted=True,
            granted_at=now,
        )
        database.add(consent)
    else:
        consent.policy_version = policy_version or resolved.consent_policy_version
        consent.is_granted = True
        consent.granted_at = now
        consent.withdrawn_at = None
    database.commit()
    database.refresh(consent)
    return consent


def withdraw_consent(
    database: Session,
    user_id: UUID,
    *,
    delete_enrollment: bool = True,
) -> bool:
    """Withdraw consent and delete the derived template.

    Returns ``True`` when a consent record existed. Idempotent.
    """

    consent = get_consent(database, user_id)
    if consent is None:
        return False
    consent.is_granted = False
    consent.withdrawn_at = utcnow()
    if delete_enrollment:
        delete_enrollment_for_user(database, user_id, commit=False)
    # A user withdrawal immediately stops any capture that relied on consent.
    for session in database.scalars(
        select(ProctoringSession).where(
            ProctoringSession.user_id == user_id,
            ProctoringSession.status == SessionStatus.ACTIVE,
        )
    ):
        session.status = SessionStatus.TERMINATED
        session.ended_at = utcnow()
        session.termination_reason = "Ended after biometric consent was withdrawn."
    database.commit()
    return True


def get_enrollment(database: Session, user_id: UUID) -> FaceEnrollment | None:
    return database.scalar(select(FaceEnrollment).where(FaceEnrollment.user_id == user_id))


def delete_enrollment_for_user(database: Session, user_id: UUID, *, commit: bool = True) -> bool:
    enrollment = get_enrollment(database, user_id)
    if enrollment is None:
        return False
    database.delete(enrollment)
    if commit:
        database.commit()
    return True


def delete_enrollment(database: Session, user_id: UUID) -> bool:
    return delete_enrollment_for_user(database, user_id, commit=True)


def real_sface_extractor(
    settings: ProctoringSettings | None = None,
    *,
    extractor: BaseEmbeddingExtractor | None = None,
) -> BaseEmbeddingExtractor:
    """Return a real SFace extractor or fail loudly.

    The ``ML_EMBEDDING_BACKEND`` setting is intentionally ignored here: real
    enrollment must never fall back to the synthetic descriptor.
    """

    resolved = settings or get_proctoring_settings()
    if not resolved.enabled:
        raise EnrollmentUnavailableError("The proctoring engine is disabled by configuration.")
    candidate = extractor
    if candidate is None:
        from app.ml.config import get_ml_settings

        ml_settings = get_ml_settings()
        try:
            candidate = SFaceEmbeddingExtractor(
                ml_settings.sface_model_file,
                ml_settings.yunet_model_file,
            )
        except (EmbeddingError, OSError, ValueError) as error:
            raise EnrollmentUnavailableError(
                "The real SFace/YuNet model could not be loaded. "
                "Install both local model artifacts."
            ) from error
    if (
        not isinstance(candidate, SFaceEmbeddingExtractor)
        or candidate.info.backend != "sface"
        or candidate.info.dimension != 128
        or "synthetic" in candidate.info.name.lower()
    ):
        raise EnrollmentUnavailableError(
            "Real enrollment requires the 128-dimensional SFace embedding backend. "
            "Synthetic descriptors are never accepted for biometric enrollment."
        )
    return candidate


def _sample_quality_score(quality: Any, settings: ProctoringSettings) -> float:
    if quality is None:
        return 0.0
    blur = min(1.0, max(0.0, quality.blur_score / (settings.min_blur_score * 2.0)))
    brightness = 1.0 - min(1.0, abs(quality.brightness - 128.0) / 128.0)
    contrast = min(1.0, max(0.0, quality.contrast / (settings.min_contrast * 3.0)))
    return max(0.0, min(1.0, 0.4 * blur + 0.3 * brightness + 0.3 * contrast))


def _template_payload(
    user_id: UUID,
    vectors: np.ndarray,
    info: Any,
    enrolled_at: datetime,
) -> dict[str, Any]:
    centroid = l2_normalize(vectors.mean(axis=0))
    return {
        "version": 1,
        "subject_id": str(user_id),
        "backend": info.backend,
        "model": {
            "name": info.name,
            "version": info.version,
            "dimension": int(info.dimension),
        },
        "vectors": [[float(value) for value in row] for row in vectors],
        "centroid": [float(value) for value in centroid],
        "enrolled_at": enrolled_at.isoformat(),
    }


def enroll_face(
    database: Session,
    user: User,
    frame_payloads: list[str],
    *,
    settings: ProctoringSettings | None = None,
    extractor: BaseEmbeddingExtractor | None = None,
    detector: Callable[[np.ndarray], FaceDetectionResult] | None = None,
) -> EnrollmentOutcome:
    """Validate samples, extract real embeddings, and upsert an enrollment."""

    resolved = settings or get_proctoring_settings()
    if not frame_payloads:
        raise EnrollmentValidationError("At least one frame sample is required.")
    if len(frame_payloads) > resolved.max_enrollment_samples:
        raise EnrollmentValidationError(
            f"At most {resolved.max_enrollment_samples} samples are accepted per enrollment."
        )
    if not has_active_consent(database, user.id, resolved):
        raise ConsentRequiredError("Explicit biometric consent must be granted before enrollment.")

    real_extractor = real_sface_extractor(resolved, extractor=extractor)
    detector_fn = detector or (
        lambda image: detect_faces(image, settings=resolved, require_quality=True)
    )
    vectors: list[np.ndarray] = []
    outcomes: list[SampleOutcome] = []
    quality_scores: list[float] = []

    for index, payload in enumerate(frame_payloads):
        try:
            frame = decode_frame(payload, settings=resolved)
        except FrameValidationError as error:
            outcomes.append(
                SampleOutcome(index, False, reasons=(str(error),), face_status="invalid_frame")
            )
            continue
        detection = detector_fn(frame.image)
        if detection.status != "single_face":
            outcomes.append(
                SampleOutcome(
                    index,
                    False,
                    face_status=detection.status,
                    reasons=detection.reasons or ("Exactly one face is required.",),
                )
            )
            continue
        if (
            detection.face_ratio is not None
            and detection.face_ratio < resolved.enrollment_min_face_ratio
        ):
            outcomes.append(
                SampleOutcome(
                    index,
                    False,
                    face_status="face_too_small",
                    reasons=("Move closer to the camera and try again.",),
                )
            )
            continue
        quality_score = _sample_quality_score(detection.quality, resolved)
        if detection.quality is not None and not detection.quality.is_acceptable:
            outcomes.append(
                SampleOutcome(
                    index,
                    False,
                    quality_score=quality_score,
                    face_status=detection.status,
                    reasons=detection.quality.reasons or ("Frame quality is insufficient.",),
                )
            )
            continue
        try:
            vector = real_extractor.extract(frame.image, require_single_face=True)
        except Exception as error:  # extractor errors are domain-specific
            outcomes.append(
                SampleOutcome(
                    index,
                    False,
                    quality_score=quality_score,
                    face_status=detection.status,
                    reasons=(f"Embedding extraction failed: {type(error).__name__}.",),
                )
            )
            continue
        vector = np.asarray(vector, dtype=np.float32).reshape(-1)
        if vector.shape[0] != int(real_extractor.info.dimension) or not np.all(np.isfinite(vector)):
            outcomes.append(
                SampleOutcome(
                    index,
                    False,
                    quality_score=quality_score,
                    face_status=detection.status,
                    reasons=("The embedding was malformed.",),
                )
            )
            continue
        vectors.append(l2_normalize(vector))
        quality_scores.append(quality_score)
        outcomes.append(
            SampleOutcome(
                index,
                True,
                quality_score=quality_score,
                face_status=detection.status,
                reasons=("Sample accepted.",),
            )
        )

    if len(vectors) < resolved.min_enrollment_samples:
        raise EnrollmentValidationError(
            f"{len(vectors)} acceptable samples were captured; "
            f"at least {resolved.min_enrollment_samples} are required. "
            "Improve lighting, center one face, and try again."
        )

    matrix = np.vstack(vectors).astype(np.float32)
    now = utcnow()
    payload = _template_payload(user.id, matrix, real_extractor.info, now)
    cipher = get_biometric_cipher()
    ciphertext = cipher.encrypt(payload)
    digest = cipher.digest(payload)

    enrollment = get_enrollment(database, user.id)
    consent = get_consent(database, user.id)
    if enrollment is None:
        enrollment = FaceEnrollment(
            user_id=user.id,
            consent_id=consent.id if consent else None,
            status=EnrollmentStatus.ACTIVE,
            embedding_backend=real_extractor.info.backend,
            embedding_model=real_extractor.info.name,
            embedding_version=real_extractor.info.version,
            embedding_dimension=int(real_extractor.info.dimension),
            sample_count=len(vectors),
            quality_score=float(np.mean(quality_scores)),
            template_ciphertext=ciphertext,
            template_sha256=digest,
            enrolled_at=now,
            details={"source": "webcam", "raw_images_stored": False},
        )
        database.add(enrollment)
    else:
        enrollment.consent_id = consent.id if consent else enrollment.consent_id
        enrollment.status = EnrollmentStatus.ACTIVE
        enrollment.embedding_backend = real_extractor.info.backend
        enrollment.embedding_model = real_extractor.info.name
        enrollment.embedding_version = real_extractor.info.version
        enrollment.embedding_dimension = int(real_extractor.info.dimension)
        enrollment.sample_count = len(vectors)
        enrollment.quality_score = float(np.mean(quality_scores))
        enrollment.template_ciphertext = ciphertext
        enrollment.template_sha256 = digest
        enrollment.enrolled_at = now
        enrollment.revoked_at = None
        enrollment.details = {"source": "webcam", "raw_images_stored": False}

    database.commit()
    database.refresh(enrollment)
    return EnrollmentOutcome(enrollment=enrollment, accepted=len(vectors), outcomes=outcomes)


def load_enrollment_template(
    database: Session,
    user_id: UUID,
) -> tuple[FaceEnrollment, EnrollmentTemplate] | None:
    """Decrypt and verify the authenticated student's own template."""

    enrollment = get_enrollment(database, user_id)
    if enrollment is None or enrollment.status != EnrollmentStatus.ACTIVE:
        return None
    if enrollment.embedding_backend != "sface":
        raise EnrollmentUnavailableError(
            "Stored enrollment is not a real SFace template and cannot be used."
        )
    cipher = get_biometric_cipher()
    payload = cipher.decrypt(enrollment.template_ciphertext)
    cipher.verify_digest(payload, enrollment.template_sha256)
    vectors = np.asarray(payload.get("vectors", []), dtype=np.float32)
    if vectors.ndim != 2 or vectors.shape[0] == 0:
        raise EnrollmentValidationError("Stored template is malformed.")
    if str(payload.get("subject_id")) != str(user_id):
        raise EnrollmentValidationError("Stored template does not belong to this student.")
    template = EnrollmentTemplate(
        subject_id=str(user_id),
        vectors=vectors,
        sample_count=int(vectors.shape[0]),
    )
    return enrollment, template

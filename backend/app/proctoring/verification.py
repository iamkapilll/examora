"""Owned, calibration-gated identity verification.

Only the authenticated student's own enrollment is ever compared. Operational
verification stays disabled until consented real-data calibration is complete.
No endpoint exposes embeddings, templates, or a public facial-identification
facility.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import numpy as np
from sqlalchemy.orm import Session

from app.ml.embeddings import BaseEmbeddingExtractor
from app.ml.verification import verify_claimed_identity
from app.proctoring.config import ProctoringSettings, get_proctoring_settings
from app.proctoring.enrollment import (
    load_enrollment_template,
    real_sface_extractor,
)


@dataclass(frozen=True)
class IdentityObservation:
    status: str
    available: bool
    operational: bool
    metric: str
    score: float | None = None
    threshold: float | None = None
    reason: str = ""
    latency_ms: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "available": self.available,
            "operational": self.operational,
            "metric": self.metric,
            "score": round(self.score, 6) if self.score is not None else None,
            "threshold": round(self.threshold, 6) if self.threshold is not None else None,
            "reason": self.reason,
            "latency_ms": round(self.latency_ms, 3),
            "details": dict(self.details),
        }


def _unavailable(
    reason: str,
    *,
    metric: str,
    started: float,
    operational: bool = False,
) -> IdentityObservation:
    return IdentityObservation(
        status="unavailable",
        available=False,
        operational=operational,
        metric=metric,
        reason=reason,
        latency_ms=(time.perf_counter() - started) * 1000.0,
    )


def verify_student_identity(
    database: Session,
    user_id: UUID,
    image: np.ndarray,
    *,
    settings: ProctoringSettings | None = None,
    extractor: BaseEmbeddingExtractor | None = None,
) -> IdentityObservation:
    """Compare a probe with the student's own enrollment only."""

    resolved = settings or get_proctoring_settings()
    started = time.perf_counter()
    metric = resolved.verification_metric
    if metric not in {"cosine", "euclidean"}:
        metric = "cosine"
    if (
        not resolved.operational_verification_enabled
        or not resolved.verification_calibration_approved
    ):
        return _unavailable(
            "Operational identity verification is disabled until consented "
            "real-data calibration and threshold review are complete and approved.",
            metric=metric,
            started=started,
        )

    loaded = load_enrollment_template(database, user_id)
    if loaded is None:
        return _unavailable(
            "No active face enrollment exists for this student.",
            metric=metric,
            started=started,
            operational=True,
        )
    _enrollment, template = loaded

    try:
        real_extractor = real_sface_extractor(resolved, extractor=extractor)
        probe = real_extractor.extract(image, require_single_face=True)
    except Exception as error:
        return _unavailable(
            f"Identity probe could not be produced: {type(error).__name__}.",
            metric=metric,
            started=started,
            operational=True,
        )

    try:
        result = verify_claimed_identity(
            np.asarray(probe, dtype=np.float32),
            str(user_id),
            {str(user_id): template},
            metric=metric,
        )
    except ValueError as error:
        return _unavailable(
            f"Identity comparison failed: {error}",
            metric=metric,
            started=started,
            operational=True,
        )

    status = result.status
    if status == "unknown_identity":
        status = "unavailable"
    reason = result.reasons[0] if result.reasons else "Identity comparison completed."
    return IdentityObservation(
        status=status,
        available=True,
        operational=True,
        metric=metric,
        score=result.claimed_score,
        threshold=result.threshold,
        reason=reason,
        latency_ms=(time.perf_counter() - started) * 1000.0,
        details={"calibrated": False},
    )

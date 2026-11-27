"""Face detection states built on the Phase 2 YuNet helpers."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.ml.preprocessing import (
    FaceDetectorError,
    assess_quality,
    detect_faces_yunet,
)
from app.ml.types import FaceBox, QualityReport
from app.proctoring.config import ProctoringSettings, get_proctoring_settings


@dataclass(frozen=True)
class FaceDetectionResult:
    """Structured detector output with an explicit availability state."""

    status: str
    available: bool
    faces: tuple[FaceBox, ...] = ()
    quality: QualityReport | None = None
    face_ratio: float | None = None
    latency_ms: float = 0.0
    reasons: tuple[str, ...] = ()
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "available": self.available,
            "face_count": len(self.faces),
            "faces": [face.to_dict() for face in self.faces],
            "quality": self.quality.to_dict() if self.quality else None,
            "face_ratio": round(self.face_ratio, 5) if self.face_ratio is not None else None,
            "latency_ms": round(self.latency_ms, 3),
            "reasons": list(self.reasons),
            "details": dict(self.details),
        }


def detector_available(settings: ProctoringSettings | None = None) -> bool:
    resolved = settings or get_proctoring_settings()
    return resolved.effective_yunet_path.is_file()


def detect_faces(
    image: np.ndarray,
    *,
    settings: ProctoringSettings | None = None,
    require_quality: bool = True,
) -> FaceDetectionResult:
    """Detect faces and classify the frame into one explicit state."""

    resolved = settings or get_proctoring_settings()
    started = time.perf_counter()
    path = resolved.effective_yunet_path
    if not path.is_file():
        return FaceDetectionResult(
            status="unavailable",
            available=False,
            latency_ms=(time.perf_counter() - started) * 1000.0,
            reasons=("The YuNet detector model is not installed on the server.",),
        )

    try:
        faces = detect_faces_yunet(
            image,
            path,
            score_threshold=resolved.yunet_score_threshold,
            nms_threshold=resolved.yunet_nms_threshold,
        )
    except FaceDetectorError as error:
        return FaceDetectionResult(
            status="unavailable",
            available=False,
            latency_ms=(time.perf_counter() - started) * 1000.0,
            reasons=(str(error),),
        )

    quality = assess_quality(
        image,
        min_blur_score=resolved.min_blur_score,
        min_brightness=resolved.min_brightness,
        max_brightness=resolved.max_brightness,
        min_contrast=resolved.min_contrast,
    )
    height, width = image.shape[:2]
    image_area = float(width * height)
    face_ratio = (faces[0].area / image_area) if faces and image_area else None
    reasons: list[str] = []

    if not faces:
        status = "no_face"
        reasons.append("No face was detected in the frame.")
    elif len(faces) > resolved.max_faces_allowed:
        status = "multiple_faces"
        reasons.append(f"{len(faces)} faces were detected; one is expected.")
    elif face_ratio is not None and face_ratio < resolved.min_face_ratio:
        status = "poor_quality"
        reasons.append("The detected face is too small in the frame.")
    elif require_quality and not quality.is_acceptable:
        status = "poor_quality"
        reasons.extend(quality.reasons)
    else:
        status = "single_face"

    return FaceDetectionResult(
        status=status,
        available=True,
        faces=tuple(faces),
        quality=quality,
        face_ratio=face_ratio,
        latency_ms=(time.perf_counter() - started) * 1000.0,
        reasons=tuple(reasons),
    )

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
    # ``quality`` is measured on the detected face crop, the relevant region
    # for enrollment. ``frame_quality`` is retained as a diagnostic only.
    quality: QualityReport | None = None
    frame_quality: QualityReport | None = None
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
            "frame_quality": self.frame_quality.to_dict() if self.frame_quality else None,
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
    height, width = image.shape[:2]
    quality_thresholds = {
        "min_blur_score": resolved.min_blur_score,
        "min_brightness": resolved.min_brightness,
        "max_brightness": resolved.max_brightness,
        "min_contrast": resolved.min_contrast,
    }
    details: dict[str, Any] = {
        "frame_dimensions": {"width": width, "height": height},
        "quality_scope": "detected_face_crop",
        "frame_quality_scope": "full_frame_diagnostic_only",
        "quality_gate_applied": require_quality,
        "minimum_face_ratio": (
            resolved.enrollment_min_face_ratio if require_quality else resolved.min_face_ratio
        ),
        "quality_thresholds": quality_thresholds,
    }
    path = resolved.effective_yunet_path
    if not path.is_file():
        return FaceDetectionResult(
            status="unavailable",
            available=False,
            latency_ms=(time.perf_counter() - started) * 1000.0,
            reasons=("The YuNet detector model is not installed on the server.",),
            details={**details, "rejection_reason": "YuNet model unavailable."},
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
            details={**details, "rejection_reason": "YuNet detection failed."},
        )

    frame_quality = assess_quality(
        image,
        min_blur_score=resolved.min_blur_score,
        min_brightness=resolved.min_brightness,
        max_brightness=resolved.max_brightness,
        min_contrast=resolved.min_contrast,
    )
    image_area = float(width * height)
    face_ratio = (faces[0].area / image_area) if faces and image_area else None
    quality = frame_quality
    face_dimensions = None
    if faces:
        face = faces[0]
        x1 = max(0, min(width, face.x))
        y1 = max(0, min(height, face.y))
        x2 = max(x1, min(width, face.x + face.width))
        y2 = max(y1, min(height, face.y + face.height))
        crop = image[y1:y2, x1:x2]
        face_dimensions = {"width": int(crop.shape[1]), "height": int(crop.shape[0])}
        if crop.size:
            quality = assess_quality(
                crop,
                min_blur_score=resolved.min_blur_score,
                min_brightness=resolved.min_brightness,
                max_brightness=resolved.max_brightness,
                min_contrast=resolved.min_contrast,
            )
    details.update(
        {
            "face_dimensions": face_dimensions,
            "face_ratio": round(face_ratio, 5) if face_ratio is not None else None,
            "face_crop_quality": quality.to_dict() if faces else None,
            "frame_quality": frame_quality.to_dict(),
        }
    )
    reasons: list[str] = []
    minimum_face_ratio = (
        resolved.enrollment_min_face_ratio if require_quality else resolved.min_face_ratio
    )

    if not faces:
        status = "no_face"
        reasons.append("No face was detected in the frame.")
    elif len(faces) > resolved.max_faces_allowed:
        status = "multiple_faces"
        reasons.append(f"{len(faces)} faces were detected; one is expected.")
    elif face_ratio is not None and face_ratio < minimum_face_ratio:
        status = "poor_quality"
        reasons.append(
            "The detected face is too small for "
            f"{'enrollment' if require_quality else 'monitoring'} "
            f"({face_ratio:.1%} of the frame; minimum {minimum_face_ratio:.1%})."
        )
    elif require_quality and not quality.is_acceptable:
        status = "poor_quality"
        reasons.extend(quality.reasons)
    else:
        status = "single_face"

    details["rejection_reason"] = "; ".join(reasons) if reasons else None
    return FaceDetectionResult(
        status=status,
        available=True,
        faces=tuple(faces),
        quality=quality,
        frame_quality=frame_quality,
        face_ratio=face_ratio,
        latency_ms=(time.perf_counter() - started) * 1000.0,
        reasons=tuple(reasons),
        details=details,
    )

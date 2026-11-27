"""MediaPipe FaceLandmarker wrapper.

MediaPipe 1.2.x exposes the Tasks API only. The local ``face_landmarker.task``
model returns 478 normalized landmarks (468 face points plus iris points). The
model file is downloaded into the ignored artifact directory and is never
committed.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from app.proctoring.config import ProctoringSettings, get_proctoring_settings

_LOCK = threading.Lock()


class LandmarkerUnavailable(RuntimeError):
    """Raised when MediaPipe or the local landmark model is unavailable."""


@dataclass(frozen=True)
class LandmarkResult:
    """Normalized landmarks and an explicit availability state."""

    available: bool
    status: str
    points: tuple[tuple[float, float, float], ...] = ()
    image_width: int = 0
    image_height: int = 0
    reasons: tuple[str, ...] = ()
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def has_iris(self) -> bool:
        return len(self.points) >= 478

    def pixels(self) -> np.ndarray:
        """Return landmarks scaled to pixel coordinates for solvePnP."""

        if not self.available or not self.points:
            return np.empty((0, 2), dtype=np.float64)
        matrix = np.asarray(self.points, dtype=np.float64)
        return np.column_stack((matrix[:, 0] * self.image_width, matrix[:, 1] * self.image_height))

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "status": self.status,
            "landmark_count": len(self.points),
            "iris_available": self.has_iris,
            "reasons": list(self.reasons),
            "details": dict(self.details),
        }


def landmarker_available(settings: ProctoringSettings | None = None) -> bool:
    resolved = settings or get_proctoring_settings()
    return resolved.effective_landmarker_path.is_file()


class FaceLandmarkerService:
    """Lazily created, process-wide MediaPipe landmarker."""

    def __init__(self, settings: ProctoringSettings | None = None) -> None:
        self.settings = settings or get_proctoring_settings()
        self._landmarker: Any | None = None
        self._error: str | None = None

    def _ensure_loaded(self) -> Any:
        if self._landmarker is not None:
            return self._landmarker
        if self._error is not None:
            raise LandmarkerUnavailable(self._error)
        path: Path = self.settings.effective_landmarker_path
        if not path.is_file():
            self._error = "The MediaPipe face landmark model is not installed on the server."
            raise LandmarkerUnavailable(self._error)
        try:
            import mediapipe as mp
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision
        except ImportError as error:  # pragma: no cover - environment dependent
            self._error = "MediaPipe is not installed in this environment."
            raise LandmarkerUnavailable(self._error) from error

        options = vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(path)),
            running_mode=vision.RunningMode.IMAGE,
            num_faces=1,
            min_face_detection_confidence=0.5,
            min_face_presence_confidence=0.5,
            min_tracking_confidence=0.5,
            output_face_blendshapes=False,
            output_facial_transformation_matrixes=False,
        )
        self._landmarker = vision.FaceLandmarker.create_from_options(options)
        self._mp = mp
        return self._landmarker

    def detect(self, image: np.ndarray) -> LandmarkResult:
        height, width = image.shape[:2]
        try:
            with _LOCK:
                landmarker = self._ensure_loaded()
                rgb = np.ascontiguousarray(image[:, :, ::-1])
                mp_image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
                result = landmarker.detect(mp_image)
        except LandmarkerUnavailable as error:
            return LandmarkResult(
                available=False,
                status="unavailable",
                image_width=width,
                image_height=height,
                reasons=(str(error),),
            )
        except Exception as error:  # MediaPipe raises framework-specific errors.
            return LandmarkResult(
                available=False,
                status="error",
                image_width=width,
                image_height=height,
                reasons=(f"Landmark extraction failed: {type(error).__name__}.",),
            )

        if not result.face_landmarks:
            return LandmarkResult(
                available=True,
                status="no_landmarks",
                image_width=width,
                image_height=height,
                reasons=("No facial landmarks were detected.",),
            )
        points = tuple(
            (float(point.x), float(point.y), float(point.z)) for point in result.face_landmarks[0]
        )
        return LandmarkResult(
            available=True,
            status="detected",
            points=points,
            image_width=width,
            image_height=height,
            details={"landmark_count": len(points)},
        )

    def close(self) -> None:
        """Release MediaPipe resources during application shutdown."""

        with _LOCK:
            if self._landmarker is not None:
                self._landmarker.close()
                self._landmarker = None


_SERVICE: FaceLandmarkerService | None = None


def get_landmarker_service(
    settings: ProctoringSettings | None = None,
) -> FaceLandmarkerService:
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = FaceLandmarkerService(settings)
    return _SERVICE


def close_landmarker_service() -> None:
    """Close the process-wide service if it was initialized."""

    if _SERVICE is not None:
        _SERVICE.close()

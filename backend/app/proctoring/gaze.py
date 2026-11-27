"""Approximate iris-based gaze estimation.

This is a rough geometric estimate, not eye tracking. It depends on MediaPipe's
478-point model, on adequate lighting, and on a roughly frontal face. Glasses,
make-up, occlusions, and camera angle change the result. Never treat a gaze
label as proof that a student was inattentive or cheating.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

from app.proctoring.config import ProctoringSettings, get_proctoring_settings
from app.proctoring.landmarks import LandmarkResult

# Eye corner, eyelid, and iris indices from the 478-point FaceMesh model.
LEFT_EYE_INNER = 133
LEFT_EYE_OUTER = 33
LEFT_IRIS = 468
LEFT_EYE_TOP = 159
LEFT_EYE_BOTTOM = 145

RIGHT_EYE_INNER = 362
RIGHT_EYE_OUTER = 263
RIGHT_IRIS = 473
RIGHT_EYE_TOP = 386
RIGHT_EYE_BOTTOM = 374

_MIN_LANDMARKS = 478
DIRECTIONS = ("forward", "left", "right", "up", "down", "uncertain", "unavailable")


@dataclass(frozen=True)
class GazeResult:
    available: bool
    direction: str
    horizontal_ratio: float | None = None
    vertical_ratio: float | None = None
    confidence: float = 0.0
    reasons: tuple[str, ...] = ()
    latency_ms: float = 0.0

    def to_dict(self) -> dict[str, object]:
        return {
            "available": self.available,
            "direction": self.direction,
            "horizontal_ratio": (
                round(self.horizontal_ratio, 4) if self.horizontal_ratio is not None else None
            ),
            "vertical_ratio": (
                round(self.vertical_ratio, 4) if self.vertical_ratio is not None else None
            ),
            "confidence": round(self.confidence, 4),
            "reasons": list(self.reasons),
            "latency_ms": round(self.latency_ms, 3),
        }


def _ratio(value: float, low: float, high: float) -> float | None:
    span = high - low
    if abs(span) < 1e-6:
        return None
    return (value - low) / span


def _eye_ratio(
    points: np.ndarray,
    iris: int,
    corner_a: int,
    corner_b: int,
    top: int,
    bottom: int,
) -> tuple[float | None, float | None]:
    corner_x = (points[corner_a, 0], points[corner_b, 0])
    corner_y = (points[top, 1], points[bottom, 1])
    horizontal = _ratio(points[iris, 0], min(corner_x), max(corner_x))
    vertical = _ratio(points[iris, 1], min(corner_y), max(corner_y))
    return horizontal, vertical


def estimate_gaze(
    landmarks: LandmarkResult,
    *,
    settings: ProctoringSettings | None = None,
) -> GazeResult:
    resolved = settings or get_proctoring_settings()
    started = time.perf_counter()
    if not landmarks.available:
        return GazeResult(
            available=False,
            direction="unavailable",
            reasons=landmarks.reasons or ("Landmarks are unavailable.",),
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )
    if landmarks.status != "detected" or len(landmarks.points) < _MIN_LANDMARKS:
        return GazeResult(
            available=False,
            direction="uncertain",
            reasons=("Iris landmarks are unavailable; the 478-point model is required.",),
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    points = landmarks.pixels()
    if points.shape[0] < _MIN_LANDMARKS:
        return GazeResult(
            available=False,
            direction="uncertain",
            reasons=("Landmark coordinates are incomplete.",),
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    left_h, left_v = _eye_ratio(
        points, LEFT_IRIS, LEFT_EYE_OUTER, LEFT_EYE_INNER, LEFT_EYE_TOP, LEFT_EYE_BOTTOM
    )
    right_h, right_v = _eye_ratio(
        points, RIGHT_IRIS, RIGHT_EYE_OUTER, RIGHT_EYE_INNER, RIGHT_EYE_TOP, RIGHT_EYE_BOTTOM
    )
    horizontal_values = [value for value in (left_h, right_h) if value is not None]
    vertical_values = [value for value in (left_v, right_v) if value is not None]
    if not horizontal_values or not vertical_values:
        return GazeResult(
            available=False,
            direction="uncertain",
            reasons=("Eye geometry was too small to estimate gaze.",),
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    horizontal = float(np.mean(horizontal_values))
    vertical = float(np.mean(vertical_values))

    low_h, high_h = resolved.gaze_horizontal_low, resolved.gaze_horizontal_high
    low_v, high_v = resolved.gaze_vertical_low, resolved.gaze_vertical_high
    horizontal_deviation = max(low_h - horizontal, horizontal - high_h, 0.0)
    vertical_deviation = max(low_v - vertical, vertical - high_v, 0.0)
    confidence = max(horizontal_deviation, vertical_deviation) / 0.5
    confidence = max(0.0, min(1.0, confidence))

    if horizontal_deviation <= 0.0 and vertical_deviation <= 0.0:
        direction = "forward"
        reasons = ("Iris position is inside the forward-looking band.",)
    elif horizontal_deviation >= vertical_deviation:
        direction = "left" if horizontal < low_h else "right"
        reasons = (f"Iris position is outside the horizontal band ({direction}).",)
    else:
        direction = "up" if vertical < low_v else "down"
        reasons = (f"Iris position is outside the vertical band ({direction}).",)

    if confidence < resolved.gaze_min_confidence and direction != "forward":
        return GazeResult(
            available=True,
            direction="uncertain",
            horizontal_ratio=horizontal,
            vertical_ratio=vertical,
            confidence=confidence,
            reasons=("Gaze confidence is below the configured minimum.",),
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    return GazeResult(
        available=True,
        direction=direction,
        horizontal_ratio=horizontal,
        vertical_ratio=vertical,
        confidence=confidence,
        reasons=reasons,
        latency_ms=(time.perf_counter() - started) * 1000.0,
    )


def gaze_is_sustained(duration_seconds: float, settings: ProctoringSettings | None = None) -> bool:
    resolved = settings or get_proctoring_settings()
    return duration_seconds >= resolved.gaze_sustain_seconds

"""Head-pose estimation from MediaPipe landmarks with OpenCV solvePnP.

The angles are approximate. A generic 3-D face model and an estimated pinhole
camera are used because the browser does not provide camera intrinsics. Lighting,
glasses, and extreme angles reduce accuracy. Unusual orientation is an
observation for human review, never evidence of misconduct.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

import cv2
import numpy as np

from app.proctoring.config import ProctoringSettings, get_proctoring_settings
from app.proctoring.landmarks import LandmarkResult

# MediaPipe FaceMesh landmark indices.
NOSE_TIP = 1
CHIN = 152
LEFT_EYE_OUTER = 33
RIGHT_EYE_OUTER = 263
LEFT_MOUTH = 61
RIGHT_MOUTH = 291

_MODEL_POINTS = np.array(
    [
        (0.0, 0.0, 0.0),  # nose tip
        (0.0, -330.0, -65.0),  # chin
        (-225.0, 170.0, -135.0),  # left eye outer corner
        (225.0, 170.0, -135.0),  # right eye outer corner
        (-150.0, -150.0, -125.0),  # left mouth corner
        (150.0, -150.0, -125.0),  # right mouth corner
    ],
    dtype=np.float64,
)
_LANDMARK_ORDER = (
    NOSE_TIP,
    CHIN,
    LEFT_EYE_OUTER,
    RIGHT_EYE_OUTER,
    LEFT_MOUTH,
    RIGHT_MOUTH,
)


@dataclass(frozen=True)
class HeadPoseResult:
    available: bool
    status: str
    yaw: float | None = None
    pitch: float | None = None
    roll: float | None = None
    confidence: float = 0.0
    reprojection_error: float | None = None
    reasons: tuple[str, ...] = ()
    latency_ms: float = 0.0

    def to_dict(self) -> dict[str, object]:
        return {
            "available": self.available,
            "status": self.status,
            "yaw": round(self.yaw, 2) if self.yaw is not None else None,
            "pitch": round(self.pitch, 2) if self.pitch is not None else None,
            "roll": round(self.roll, 2) if self.roll is not None else None,
            "confidence": round(self.confidence, 4),
            "reprojection_error": (
                round(self.reprojection_error, 3) if self.reprojection_error is not None else None
            ),
            "reasons": list(self.reasons),
            "latency_ms": round(self.latency_ms, 3),
        }


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _normalize_angle(value: float) -> float:
    while value > 180.0:
        value -= 360.0
    while value < -180.0:
        value += 360.0
    return value


def _camera_matrix(width: int, height: int) -> np.ndarray:
    focal = float(max(width, height))
    return np.array(
        [[focal, 0.0, width / 2.0], [0.0, focal, height / 2.0], [0.0, 0.0, 1.0]],
        dtype=np.float64,
    )


def estimate_head_pose(
    landmarks: LandmarkResult,
    *,
    settings: ProctoringSettings | None = None,
) -> HeadPoseResult:
    """Estimate yaw/pitch/roll in degrees.

    Sign conventions: yaw and roll are positive toward the image right / clockwise.
    Pitch is positive when the face tilts up in the solved pose. Values are
    smoothed by the caller if needed; nothing here is a medical measurement.
    """

    resolved = settings or get_proctoring_settings()
    started = time.perf_counter()
    if not landmarks.available:
        return HeadPoseResult(
            available=False,
            status="unavailable",
            reasons=landmarks.reasons or ("Landmarks are unavailable.",),
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )
    if landmarks.status != "detected" or len(landmarks.points) <= max(_LANDMARK_ORDER):
        return HeadPoseResult(
            available=False,
            status="uncertain",
            reasons=("Not enough facial landmarks for head-pose estimation.",),
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    points = landmarks.pixels()
    image_points = np.array([points[index] for index in _LANDMARK_ORDER], dtype=np.float64)
    camera = _camera_matrix(landmarks.image_width, landmarks.image_height)
    distortion = np.zeros((4, 1), dtype=np.float64)

    success, rotation_vector, translation_vector = cv2.solvePnP(
        _MODEL_POINTS,
        image_points,
        camera,
        distortion,
        flags=cv2.SOLVEPNP_ITERATIVE,
    )
    if not success:
        return HeadPoseResult(
            available=False,
            status="uncertain",
            reasons=("OpenCV solvePnP could not solve the head pose.",),
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    rotation_matrix, _ = cv2.Rodrigues(rotation_vector)
    angles, *_ = cv2.RQDecomp3x3(rotation_matrix)
    pitch_raw, yaw_raw, roll_raw = (float(value) for value in angles[:3])
    yaw = _normalize_angle(yaw_raw)
    if yaw > 90.0:
        yaw -= 180.0
    elif yaw < -90.0:
        yaw += 180.0
    pitch = _normalize_angle(pitch_raw)
    roll = _normalize_angle(roll_raw)

    # Anchor the yaw sign to the visible nose displacement so the reported
    # direction matches what a human sees, independent of model conventions.
    left_eye = image_points[2]
    right_eye = image_points[3]
    eye_mid_x = (left_eye[0] + right_eye[0]) / 2.0
    eye_distance = max(abs(right_eye[0] - left_eye[0]), 1.0)
    nose_offset = (image_points[0][0] - eye_mid_x) / eye_distance
    if nose_offset * yaw < 0:
        yaw = -yaw

    projected, _ = cv2.projectPoints(
        _MODEL_POINTS, rotation_vector, translation_vector, camera, distortion
    )
    errors = np.linalg.norm(projected.reshape(-1, 2) - image_points, axis=1)
    reprojection_error = float(np.mean(errors))
    confidence = _clamp(1.0 - reprojection_error / (0.06 * max(landmarks.image_width, 1)), 0.0, 1.0)
    if confidence < resolved.pose_min_confidence:
        return HeadPoseResult(
            available=True,
            status="uncertain",
            yaw=yaw,
            pitch=pitch,
            roll=roll,
            confidence=confidence,
            reprojection_error=reprojection_error,
            reasons=("Head-pose confidence is below the configured minimum.",),
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    thresholds = resolved.pose_thresholds
    outside = [
        name
        for name, value in (("yaw", yaw), ("pitch", pitch), ("roll", roll))
        if abs(value) > thresholds[name]
    ]
    status = "unusual" if outside else "forward"
    reasons = (
        [f"{name} exceeded its configured range." for name in outside]
        if outside
        else ["Head orientation is within the configured range."]
    )
    return HeadPoseResult(
        available=True,
        status=status,
        yaw=yaw,
        pitch=pitch,
        roll=roll,
        confidence=confidence,
        reprojection_error=reprojection_error,
        reasons=tuple(reasons),
        latency_ms=(time.perf_counter() - started) * 1000.0,
    )


@dataclass
class SustainedSignal:
    """Accumulated duration for a boolean observation keyed by signal name."""

    key: str
    started_at: float | None = None
    last_seen_at: float | None = None
    duration_seconds: float = 0.0

    def observe(self, active: bool, timestamp: float) -> float:
        if not active:
            self.started_at = None
            self.last_seen_at = None
            self.duration_seconds = 0.0
            return 0.0
        if self.started_at is None:
            self.started_at = timestamp
        self.last_seen_at = timestamp
        self.duration_seconds = max(0.0, timestamp - self.started_at)
        return self.duration_seconds


class SustainedSignalTracker:
    """Small helper used by tests and the browser-facing diagnostics.

    The backend is stateless per frame, so the frontend mirrors this logic and
    submits the measured duration. Keeping the rule here documents the intended
    behaviour and makes it testable without a camera.
    """

    def __init__(self) -> None:
        self._signals: dict[str, SustainedSignal] = {}

    def observe(self, key: str, active: bool, timestamp: float) -> float:
        signal = self._signals.setdefault(key, SustainedSignal(key))
        return signal.observe(active, timestamp)

    def reset(self, key: str | None = None) -> None:
        if key is None:
            self._signals.clear()
        else:
            self._signals.pop(key, None)


def pose_is_sustained(
    tracker: SustainedSignalTracker,
    result: HeadPoseResult,
    timestamp: float,
    *,
    settings: ProctoringSettings | None = None,
) -> bool:
    resolved = settings or get_proctoring_settings()
    duration = tracker.observe("head_pose_unusual", result.status == "unusual", timestamp)
    return duration >= resolved.pose_sustain_seconds


def angle_degrees(delta_x: float, delta_y: float) -> float:
    return math.degrees(math.atan2(delta_y, delta_x))

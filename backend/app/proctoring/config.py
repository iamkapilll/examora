"""Configuration for the Phase 3 proctoring engine.

Defaults are conservative and safe. Every option can be overridden with a
``PROCTORING_`` environment variable in the ignored ``backend/.env`` file.
Thresholds are starting points, not calibrated biometric operating points.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.ml.config import get_ml_settings

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class ProctoringSettings(BaseSettings):
    """Validated thresholds and limits for capture, CV, and rules."""

    model_config = SettingsConfigDict(
        env_prefix="PROCTORING_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    enabled: bool = True

    # Operational identity verification stays off until consented real-data
    # calibration has been completed and reviewed. Detection, pose, gaze, and
    # audio diagnostics do not depend on this flag.
    operational_verification_enabled: bool = False
    verification_calibration_approved: bool = False
    verification_metric: str = "cosine"

    # Local model files. They are downloaded into the ignored artifact folder.
    landmarker_model_path: Path | None = None
    yunet_model_path: Path | None = None

    # Frame transport. The browser sends sampled JPEG/PNG/WebP frames as base64.
    max_frame_bytes: int = Field(default=2_500_000, ge=1024)
    max_frame_dimension: int = Field(default=1600, ge=160)
    min_frame_dimension: int = Field(default=160, ge=32)
    max_frames_per_session: int = Field(default=1800, ge=1)
    min_frame_interval_seconds: float = Field(default=0.4, ge=0.0)

    # Enrollment.
    min_enrollment_samples: int = Field(default=4, ge=1)
    max_enrollment_samples: int = Field(default=8, ge=1)
    enrollment_quality_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    enrollment_min_face_ratio: float = Field(default=0.06, ge=0.0, le=1.0)

    # Face detection and image quality.
    yunet_score_threshold: float = Field(default=0.85, ge=0.0, le=1.0)
    yunet_nms_threshold: float = Field(default=0.3, ge=0.0, le=1.0)
    min_face_ratio: float = Field(default=0.03, ge=0.0, le=1.0)
    min_blur_score: float = Field(default=40.0, ge=0.0)
    min_brightness: float = Field(default=30.0, ge=0.0, le=255.0)
    max_brightness: float = Field(default=230.0, ge=0.0, le=255.0)
    min_contrast: float = Field(default=8.0, ge=0.0)
    max_faces_allowed: int = Field(default=1, ge=1, le=10)

    # Head pose (degrees).
    pose_yaw_threshold: float = Field(default=28.0, ge=1.0, le=90.0)
    pose_pitch_threshold: float = Field(default=22.0, ge=1.0, le=90.0)
    pose_roll_threshold: float = Field(default=25.0, ge=1.0, le=90.0)
    pose_sustain_seconds: float = Field(default=3.0, ge=0.0)
    pose_min_confidence: float = Field(default=0.45, ge=0.0, le=1.0)

    # Gaze ratios are measured inside each eye box: 0 = left/top, 1 = right/bottom.
    gaze_horizontal_low: float = Field(default=0.38, ge=0.0, le=1.0)
    gaze_horizontal_high: float = Field(default=0.62, ge=0.0, le=1.0)
    gaze_vertical_low: float = Field(default=0.40, ge=0.0, le=1.0)
    gaze_vertical_high: float = Field(default=0.60, ge=0.0, le=1.0)
    gaze_sustain_seconds: float = Field(default=3.0, ge=0.0)
    gaze_min_confidence: float = Field(default=0.35, ge=0.0, le=1.0)

    # Audio levels are normalized RMS/peak values computed in the browser.
    audio_rms_threshold: float = Field(default=0.08, ge=0.0, le=1.0)
    audio_peak_threshold: float = Field(default=0.35, ge=0.0, le=1.0)
    audio_sustain_seconds: float = Field(default=2.0, ge=0.0)
    audio_max_window_seconds: float = Field(default=10.0, ge=0.1, le=60.0)

    # Rule engine.
    event_cooldown_seconds: float = Field(default=8.0, ge=0.0)
    event_duplicate_window_seconds: float = Field(default=3.0, ge=0.0)
    escalation_count: int = Field(default=3, ge=1)
    quality_sustain_seconds: float = Field(default=2.0, ge=0.0)

    # Sessions and retention.
    session_max_duration_minutes: int = Field(default=240, ge=1)
    event_retention_days: int = Field(default=90, ge=1)
    session_retention_days: int = Field(default=365, ge=1)
    biometric_retention_days: int = Field(default=180, ge=1)
    consent_policy_version: str = "2026-11"

    @model_validator(mode="after")
    def validate_threshold_relationships(self) -> ProctoringSettings:
        if self.max_frame_dimension < self.min_frame_dimension:
            raise ValueError("PROCTORING_MAX_FRAME_DIMENSION must not be below the minimum.")
        if self.max_enrollment_samples < self.min_enrollment_samples:
            raise ValueError("PROCTORING_MAX_ENROLLMENT_SAMPLES must not be below the minimum.")
        if self.gaze_horizontal_low >= self.gaze_horizontal_high:
            raise ValueError("Horizontal gaze low threshold must be below its high threshold.")
        if self.gaze_vertical_low >= self.gaze_vertical_high:
            raise ValueError("Vertical gaze low threshold must be below its high threshold.")
        if self.min_brightness >= self.max_brightness:
            raise ValueError("Minimum brightness must be below maximum brightness.")
        return self

    @property
    def effective_yunet_path(self) -> Path:
        return self.yunet_model_path or get_ml_settings().yunet_model_file

    @property
    def effective_landmarker_path(self) -> Path:
        configured = self.landmarker_model_path
        if configured is not None:
            return configured
        return get_ml_settings().models_dir / "face_landmarker.task"

    @property
    def pose_thresholds(self) -> dict[str, float]:
        return {
            "yaw": self.pose_yaw_threshold,
            "pitch": self.pose_pitch_threshold,
            "roll": self.pose_roll_threshold,
        }

    @property
    def gaze_thresholds(self) -> dict[str, float]:
        return {
            "horizontal_low": self.gaze_horizontal_low,
            "horizontal_high": self.gaze_horizontal_high,
            "vertical_low": self.gaze_vertical_low,
            "vertical_high": self.gaze_vertical_high,
        }


@lru_cache
def get_proctoring_settings() -> ProctoringSettings:
    return ProctoringSettings()

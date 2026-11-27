"""Configuration for the Phase 2 ML engine.

All values have safe local defaults. Optional environment variables use the
``ML_`` prefix (for example ``ML_DATA_DIR`` or ``ML_EMBEDDING_BACKEND``) and are
read from the same ignored ``backend/.env`` file as the Phase 1 settings.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# app/ml/config.py -> app/ml -> app -> backend
BACKEND_ROOT = Path(__file__).resolve().parents[2]


class MLSettings(BaseSettings):
    """Validated ML paths and thresholds.

    ``auto`` uses the real SFace model when both ONNX files are present and
    falls back to the deterministic synthetic descriptor otherwise. Tests and
    notebooks use the synthetic descriptor explicitly so they never depend on
    biometric data or downloaded model files.
    """

    model_config = SettingsConfigDict(
        env_prefix="ML_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    data_dir: Path = BACKEND_ROOT / "ml-data"
    artifacts_dir: Path = BACKEND_ROOT / "model-artifacts"
    embedding_backend: Literal["auto", "sface", "synthetic"] = "auto"
    embedding_dimension: int = Field(default=128, ge=8, le=4096)
    synthetic_embedding_dimension: int = Field(default=128, ge=8, le=4096)

    sface_model_path: Path | None = None
    yunet_model_path: Path | None = None

    # SFace cosine threshold from the OpenCV Zoo demo. Calibrate on real,
    # consented validation data before using this value in production.
    verification_threshold: float = Field(default=0.363, ge=-1.0, le=1.0)
    verification_distance_threshold: float = Field(default=1.128, ge=0.0)
    verification_margin: float = Field(default=0.05, ge=0.0)
    inconclusive_band: float = Field(default=0.03, ge=0.0)

    random_seed: int = 42
    min_samples_per_class: int = Field(default=3, ge=1)
    min_classes: int = Field(default=2, ge=2)
    test_size: float = Field(default=0.2, gt=0.0, lt=1.0)
    validation_size: float = Field(default=0.2, gt=0.0, lt=1.0)
    cv_folds: int = Field(default=3, ge=2)
    latency_repeats: int = Field(default=20, ge=1)

    min_blur_score: float = Field(default=50.0, ge=0.0)
    min_brightness: float = Field(default=35.0, ge=0.0, le=255.0)
    max_brightness: float = Field(default=225.0, ge=0.0, le=255.0)
    min_contrast: float = Field(default=10.0, ge=0.0)

    @property
    def models_dir(self) -> Path:
        return self.artifacts_dir / "models"

    @property
    def default_dataset_dir(self) -> Path:
        """Prefer the generated ``synthetic`` dataset when it exists."""

        candidate = self.data_dir / "synthetic"
        return candidate if candidate.is_dir() else self.data_dir

    @property
    def reports_dir(self) -> Path:
        return self.artifacts_dir / "reports"

    @property
    def sface_model_file(self) -> Path:
        return self.sface_model_path or self.models_dir / "sface.onnx"

    @property
    def yunet_model_file(self) -> Path:
        return self.yunet_model_path or self.models_dir / "yunet.onnx"

    @property
    def real_embedding_available(self) -> bool:
        return self.sface_model_file.is_file() and self.yunet_model_file.is_file()

    def ensure_directories(self) -> None:
        """Create local data/artifact directories without committing any content."""

        for directory in (self.data_dir, self.artifacts_dir, self.models_dir, self.reports_dir):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_ml_settings() -> MLSettings:
    """Return the cached ML settings (tests clear this cache when overriding env)."""

    return MLSettings()

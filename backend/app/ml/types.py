"""Shared dataclasses for the ML pipeline.

The dataclasses keep the public functions small and explicit. They also make it
easy to serialize pipeline results to JSON for reports and the admin dashboard.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np


@dataclass(frozen=True)
class SampleRecord:
    """One consented image sample.

    ``session_id`` is a capture session, not an individual frame. Splitting by
    session prevents near-identical frames from the same recording appearing in
    both training and test data.
    """

    sample_id: str
    subject_id: str
    session_id: str
    image_path: Path
    consent_granted: bool = True
    captured_at: str | None = None
    source: str = "unknown"
    relative_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "sample_id": self.sample_id,
            "subject_id": self.subject_id,
            "session_id": self.session_id,
            "image_path": str(self.image_path),
            "relative_path": self.relative_path,
            "consent_granted": self.consent_granted,
            "captured_at": self.captured_at,
            "source": self.source,
        }


@dataclass
class DatasetValidationReport:
    """Outcome of validating a manifest and its local images."""

    sample_count: int = 0
    valid_count: int = 0
    subject_count: int = 0
    session_count: int = 0
    class_counts: dict[str, int] = field(default_factory=dict)
    session_counts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    missing_files: list[str] = field(default_factory=list)
    unreadable_files: list[str] = field(default_factory=list)
    duplicate_sample_ids: list[str] = field(default_factory=list)
    duplicate_files: list[str] = field(default_factory=list)
    consent_violations: list[str] = field(default_factory=list)
    is_usable: bool = False
    min_samples_per_class: int = 3
    min_classes: int = 2

    def to_dict(self) -> dict[str, Any]:
        return {
            "sample_count": self.sample_count,
            "valid_count": self.valid_count,
            "subject_count": self.subject_count,
            "session_count": self.session_count,
            "class_counts": dict(self.class_counts),
            "session_counts": dict(self.session_counts),
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "missing_files": list(self.missing_files),
            "unreadable_files": list(self.unreadable_files),
            "duplicate_sample_ids": list(self.duplicate_sample_ids),
            "duplicate_files": list(self.duplicate_files),
            "consent_violations": list(self.consent_violations),
            "is_usable": self.is_usable,
            "min_samples_per_class": self.min_samples_per_class,
            "min_classes": self.min_classes,
        }


@dataclass(frozen=True)
class DatasetSplit:
    """Session-separated train/validation/test records."""

    train: list[SampleRecord]
    validation: list[SampleRecord]
    test: list[SampleRecord]
    seed: int
    train_sessions: tuple[str, ...]
    validation_sessions: tuple[str, ...]
    test_sessions: tuple[str, ...]

    @property
    def all_records(self) -> list[SampleRecord]:
        return [*self.train, *self.validation, *self.test]

    def to_dict(self) -> dict[str, Any]:
        return {
            "train_samples": len(self.train),
            "validation_samples": len(self.validation),
            "test_samples": len(self.test),
            "seed": self.seed,
            "train_sessions": list(self.train_sessions),
            "validation_sessions": list(self.validation_sessions),
            "test_sessions": list(self.test_sessions),
        }


@dataclass(frozen=True)
class EmbeddingModelInfo:
    """Metadata needed to interpret and persist an embedding model."""

    name: str
    version: str
    dimension: int
    license: str
    source_url: str
    backend: str
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "dimension": self.dimension,
            "license": self.license,
            "source_url": self.source_url,
            "backend": self.backend,
            "notes": self.notes,
        }


@dataclass
class EmbeddingRecord:
    """A descriptor for one sample. Vectors are biometric-adjacent artifacts."""

    sample_id: str
    subject_id: str
    session_id: str
    vector: np.ndarray
    model_name: str
    model_version: str
    dimension: int

    def __post_init__(self) -> None:
        if self.vector.ndim != 1:
            raise ValueError("Embedding vectors must be one-dimensional.")
        if self.vector.shape[0] != self.dimension:
            raise ValueError("Embedding dimension does not match the vector length.")


@dataclass
class EmbeddingBatch:
    """Embedding matrix plus labels and capture-session groups."""

    vectors: np.ndarray
    labels: np.ndarray
    groups: np.ndarray
    sample_ids: list[str]
    info: EmbeddingModelInfo
    skipped: list[dict[str, str]] = field(default_factory=list)

    def __len__(self) -> int:
        return int(self.vectors.shape[0])

    def to_dict(self) -> dict[str, Any]:
        return {
            "sample_count": len(self),
            "dimension": int(self.vectors.shape[1]) if self.vectors.ndim == 2 else 0,
            "subjects": sorted({str(label) for label in self.labels.tolist()}),
            "embedding_model": self.info.to_dict(),
            "skipped": list(self.skipped),
        }


@dataclass(frozen=True)
class QualityReport:
    """Basic image-quality checks used before embedding extraction."""

    width: int
    height: int
    blur_score: float
    brightness: float
    contrast: float
    is_acceptable: bool
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "width": self.width,
            "height": self.height,
            "blur_score": round(self.blur_score, 4),
            "brightness": round(self.brightness, 4),
            "contrast": round(self.contrast, 4),
            "is_acceptable": self.is_acceptable,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class FaceBox:
    """A face rectangle in image pixel coordinates."""

    x: int
    y: int
    width: int
    height: int
    score: float = 1.0

    @property
    def area(self) -> int:
        return max(self.width, 0) * max(self.height, 0)

    def as_tuple(self) -> tuple[int, int, int, int]:
        return self.x, self.y, self.width, self.height

    def to_dict(self) -> dict[str, Any]:
        return {
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "score": round(self.score, 4),
        }


@dataclass(frozen=True)
class FaceValidation:
    """Single-face validation result."""

    face_count: int
    faces: tuple[FaceBox, ...]
    is_valid: bool
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "face_count": self.face_count,
            "faces": [face.to_dict() for face in self.faces],
            "is_valid": self.is_valid,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class VerificationResult:
    """Claimed-identity verification outcome.

    ``status`` is one of ``verified``, ``rejected``, ``inconclusive``, or
    ``unknown_identity``. It is intentionally not a probability and must not be
    presented as proof that a student cheated.
    """

    status: str
    claimed_subject: str
    best_match_subject: str | None
    claimed_score: float | None
    best_other_score: float | None
    margin: float | None
    threshold: float
    metric: str
    scores: dict[str, float]
    reasons: tuple[str, ...]
    inconclusive_band: float
    min_margin: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "claimed_subject": self.claimed_subject,
            "best_match_subject": self.best_match_subject,
            "claimed_score": (
                round(self.claimed_score, 6) if self.claimed_score is not None else None
            ),
            "best_other_score": (
                round(self.best_other_score, 6) if self.best_other_score is not None else None
            ),
            "margin": round(self.margin, 6) if self.margin is not None else None,
            "threshold": round(self.threshold, 6),
            "metric": self.metric,
            "scores": {key: round(value, 6) for key, value in self.scores.items()},
            "reasons": list(self.reasons),
            "inconclusive_band": self.inconclusive_band,
            "min_margin": self.min_margin,
        }


@dataclass(frozen=True)
class IdentificationResult:
    """Open-set identification outcome (one probe against many templates)."""

    status: str
    best_match_subject: str | None
    best_score: float | None
    margin: float | None
    threshold: float
    metric: str
    scores: dict[str, float]
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "best_match_subject": self.best_match_subject,
            "best_score": round(self.best_score, 6) if self.best_score is not None else None,
            "margin": round(self.margin, 6) if self.margin is not None else None,
            "threshold": round(self.threshold, 6),
            "metric": self.metric,
            "scores": {key: round(value, 6) for key, value in self.scores.items()},
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class ArtifactInfo:
    """A locally generated model artifact and its integrity hash."""

    relative_path: str
    sha256: str
    size_bytes: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "relative_path": self.relative_path,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
        }

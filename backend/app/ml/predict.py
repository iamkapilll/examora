"""Trusted-local model artifact loading and internal prediction services.

Joblib uses pickle internally, so an artifact must never be accepted from an
untrusted upload, a public URL, or an arbitrary user path. Artifacts are written
by the training CLI into the ignored local artifact directory, hashed with
SHA-256, and loaded only from inside that directory. The hash is verified before
unpickling.

Phase 3 can call :class:`PredictionService` from a capture pipeline. Phase 2 does
not expose a public facial-identification endpoint.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from app.ml.train import TrainedModel
from app.ml.utils import json_safe, utc_now_iso

ARTIFACT_FORMAT_VERSION = 1


class ArtifactError(RuntimeError):
    """Base error for model artifacts."""


class UntrustedArtifactError(ArtifactError):
    """Raised when an artifact is outside the trusted local directory."""


class ArtifactIntegrityError(ArtifactError):
    """Raised when an artifact hash or structure does not match its metadata."""


@dataclass(frozen=True)
class ArtifactMetadata:
    """Everything needed to interpret a serialized classifier."""

    artifact_version: int
    algorithm: str
    classes: list[str]
    feature_dimension: int
    embedding: dict[str, Any]
    dataset_version: str
    hyperparameters: dict[str, Any]
    training: dict[str, Any]
    evaluation: dict[str, Any] | None
    created_at: str
    notes: tuple[str, ...] = ()
    sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "artifact_version": self.artifact_version,
            "algorithm": self.algorithm,
            "classes": list(self.classes),
            "feature_dimension": self.feature_dimension,
            "embedding": json_safe(self.embedding),
            "dataset_version": self.dataset_version,
            "hyperparameters": json_safe(self.hyperparameters),
            "training": json_safe(self.training),
            "evaluation": json_safe(self.evaluation),
            "created_at": self.created_at,
            "notes": list(self.notes),
            "sha256": self.sha256,
        }


@dataclass
class LoadedModel:
    """A verified artifact and its fitted Scikit-learn pipeline."""

    pipeline: Any
    metadata: ArtifactMetadata
    path: Path

    def predict(self, vector: np.ndarray, *, top_k: int = 3) -> Prediction:
        return self.predict_many(vector.reshape(1, -1), top_k=top_k)[0]

    def to_trained_model(self) -> TrainedModel:
        """Wrap a loaded pipeline for evaluation and comparison helpers."""

        training = self.metadata.training
        return TrainedModel(
            pipeline=self.pipeline,
            algorithm=self.metadata.algorithm,
            parameters=dict(self.metadata.hyperparameters),
            classes=list(self.metadata.classes),
            training_seconds=float(training.get("training_seconds", 0.0)),
            train_score=float(training.get("train_score", 0.0)),
            sample_count=int(training.get("sample_count", 0)),
            feature_dimension=self.metadata.feature_dimension,
            seed=int(training.get("seed", 42)),
        )

    def predict_many(
        self,
        vectors: np.ndarray,
        *,
        top_k: int = 3,
    ) -> list[Prediction]:
        matrix = validate_feature_matrix(vectors, self.metadata.feature_dimension)
        predictions = np.asarray(self.pipeline.predict(matrix))
        probabilities: np.ndarray | None = None
        if hasattr(self.pipeline, "predict_proba"):
            try:
                probabilities = np.asarray(self.pipeline.predict_proba(matrix), dtype=float)
            except (AttributeError, ValueError):
                probabilities = None
        results: list[Prediction] = []
        for index, label in enumerate(predictions):
            row = probabilities[index] if probabilities is not None else None
            results.append(
                Prediction.from_row(
                    predicted_subject=str(label),
                    classes=list(self.metadata.classes),
                    probabilities=row,
                    top_k=top_k,
                    algorithm=self.metadata.algorithm,
                    embedding_backend=str(self.metadata.embedding.get("backend", "unknown")),
                    dimension=self.metadata.feature_dimension,
                )
            )
        return results


@dataclass(frozen=True)
class Prediction:
    """One internal prediction. Never an automatic accusation."""

    predicted_subject: str
    confidence: float | None
    probabilities: dict[str, float] | None
    top_k: tuple[tuple[str, float], ...]
    algorithm: str
    embedding_backend: str
    dimension: int
    notes: tuple[str, ...] = ()

    @classmethod
    def from_row(
        cls,
        *,
        predicted_subject: str,
        classes: list[str],
        probabilities: np.ndarray | None,
        top_k: int,
        algorithm: str,
        embedding_backend: str,
        dimension: int,
    ) -> Prediction:
        probability_map: dict[str, float] | None = None
        ranked: list[tuple[str, float]] = []
        confidence: float | None = None
        if probabilities is not None and len(probabilities) == len(classes):
            probability_map = {
                label: float(probabilities[index]) for index, label in enumerate(classes)
            }
            ranked = sorted(probability_map.items(), key=lambda item: item[1], reverse=True)
            confidence = ranked[0][1] if ranked else None
        notes = ["Decision support only; do not use this output to accuse a student."]
        if embedding_backend == "synthetic":
            notes.append(
                "Synthetic descriptor: this prediction has no biometric meaning."
            )
        return cls(
            predicted_subject=predicted_subject,
            confidence=confidence,
            probabilities=probability_map,
            top_k=tuple(ranked[: max(1, top_k)]),
            algorithm=algorithm,
            embedding_backend=embedding_backend,
            dimension=dimension,
            notes=tuple(notes),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "predicted_subject": self.predicted_subject,
            "confidence": round(self.confidence, 6) if self.confidence is not None else None,
            "probabilities": (
                {key: round(value, 6) for key, value in self.probabilities.items()}
                if self.probabilities is not None
                else None
            ),
            "top_k": [(label, round(score, 6)) for label, score in self.top_k],
            "algorithm": self.algorithm,
            "embedding_backend": self.embedding_backend,
            "dimension": self.dimension,
            "notes": list(self.notes),
        }


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ensure_trusted(path: Path, trusted_root: Path | None) -> Path:
    resolved = path.resolve()
    if trusted_root is None:
        return resolved
    root = Path(trusted_root).resolve()
    if not resolved.is_relative_to(root):
        raise UntrustedArtifactError(
            "Model artifacts must be loaded from the configured local artifact directory."
        )
    return resolved


def save_model_artifact(
    model: TrainedModel,
    path: str | Path,
    *,
    embedding_info: dict[str, Any],
    dataset_version: str,
    evaluation: dict[str, Any] | None = None,
    notes: list[str] | None = None,
    artifact_root: str | Path | None = None,
) -> dict[str, Any]:
    """Serialize a fitted pipeline with metadata and a SHA-256 sidecar.

    The returned dictionary contains ``path``, ``relative_path``, ``sha256``, and
    ``size_bytes`` so the model registry can store verifiable provenance.
    """

    destination = Path(path)
    if destination.suffix.lower() != ".joblib":
        raise ArtifactError("Model artifacts must use the .joblib extension.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    metadata = ArtifactMetadata(
        artifact_version=ARTIFACT_FORMAT_VERSION,
        algorithm=model.algorithm,
        classes=[str(label) for label in model.classes],
        feature_dimension=int(model.feature_dimension),
        embedding=dict(embedding_info),
        dataset_version=dataset_version,
        hyperparameters=dict(model.parameters),
        training={
            "sample_count": model.sample_count,
            "training_seconds": model.training_seconds,
            "train_score": model.train_score,
            "seed": model.seed,
        },
        evaluation=evaluation,
        created_at=utc_now_iso(),
        notes=tuple(notes or []),
    )
    payload = {
        "format_version": ARTIFACT_FORMAT_VERSION,
        "metadata": metadata.to_dict(),
        "pipeline": model.pipeline,
    }
    joblib.dump(payload, destination, compress=3)
    digest = sha256_file(destination)
    size_bytes = destination.stat().st_size
    metadata_with_hash = {**metadata.to_dict(), "sha256": digest}
    sidecar = destination.with_suffix(".metadata.json")
    sidecar.write_text(json.dumps(metadata_with_hash, indent=2), encoding="utf-8")
    root = Path(artifact_root) if artifact_root is not None else destination.parent
    try:
        relative = destination.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        relative = destination.name
    return {
        "path": str(destination),
        "relative_path": relative,
        "sha256": digest,
        "size_bytes": size_bytes,
        "metadata_path": str(sidecar),
        "metadata": metadata_with_hash,
    }


def load_model_artifact(
    path: str | Path,
    *,
    trusted_root: str | Path | None,
    expected_sha256: str | None = None,
) -> LoadedModel:
    """Load a verified local artifact, refusing untrusted paths and bad hashes."""

    candidate = Path(path)
    if candidate.suffix.lower() != ".joblib":
        raise ArtifactError("Model artifacts must use the .joblib extension.")
    if not candidate.is_file():
        raise ArtifactError(f"Model artifact does not exist: {candidate.name}")
    resolved = _ensure_trusted(candidate, Path(trusted_root) if trusted_root else None)
    actual_hash = sha256_file(resolved)
    if expected_sha256 and actual_hash.lower() != expected_sha256.lower():
        raise ArtifactIntegrityError(
            "Model artifact SHA-256 does not match the registered metadata."
        )
    try:
        payload = joblib.load(resolved)
    except Exception as error:  # noqa: BLE001 - corrupt pickle payloads vary by library
        raise ArtifactIntegrityError(f"Model artifact could not be read: {error}") from error
    if not isinstance(payload, dict) or "pipeline" not in payload:
        raise ArtifactIntegrityError("Model artifact payload is not a recognized format.")
    pipeline = payload["pipeline"]
    if not hasattr(pipeline, "predict"):
        raise ArtifactIntegrityError("Model artifact does not contain a fitted classifier.")
    raw_metadata = payload.get("metadata")
    if not isinstance(raw_metadata, dict):
        raise ArtifactIntegrityError("Model artifact metadata is missing.")
    metadata = ArtifactMetadata(
        artifact_version=int(raw_metadata.get("artifact_version", 0)),
        algorithm=str(raw_metadata.get("algorithm", "unknown")),
        classes=[str(label) for label in raw_metadata.get("classes", [])],
        feature_dimension=int(raw_metadata.get("feature_dimension", 0)),
        embedding=dict(raw_metadata.get("embedding", {})),
        dataset_version=str(raw_metadata.get("dataset_version", "")),
        hyperparameters=dict(raw_metadata.get("hyperparameters", {})),
        training=dict(raw_metadata.get("training", {})),
        evaluation=raw_metadata.get("evaluation"),
        created_at=str(raw_metadata.get("created_at", "")),
        notes=tuple(str(note) for note in raw_metadata.get("notes", [])),
        sha256=actual_hash,
    )
    if metadata.feature_dimension <= 0 or not metadata.classes:
        raise ArtifactIntegrityError("Model artifact metadata is incomplete.")
    return LoadedModel(pipeline=pipeline, metadata=metadata, path=resolved)


def validate_feature_vector(
    vector: np.ndarray,
    dimension: int,
) -> np.ndarray:
    """Validate one embedding vector and return float32 of the expected shape."""

    if dimension <= 0:
        raise ValueError("Expected feature dimension must be positive.")
    array = np.asarray(vector, dtype=np.float32)
    if array.ndim == 2 and array.shape[0] == 1:
        array = array[0]
    if array.ndim != 1:
        raise ValueError("An embedding must be a one-dimensional vector.")
    if array.shape[0] != dimension:
        raise ValueError(
            f"Embedding dimension {array.shape[0]} does not match the model dimension {dimension}."
        )
    if not np.all(np.isfinite(array)):
        raise ValueError("Embedding contains NaN or infinite values.")
    return array


def validate_feature_matrix(
    vectors: np.ndarray,
    dimension: int,
) -> np.ndarray:
    """Validate a batch of embeddings before inference."""

    matrix = np.asarray(vectors, dtype=np.float32)
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    if matrix.ndim != 2 or matrix.shape[0] == 0:
        raise ValueError("At least one embedding row is required.")
    if matrix.shape[1] != dimension:
        raise ValueError(
            f"Embedding dimension {matrix.shape[1]} does not match the model dimension {dimension}."
        )
    if not np.all(np.isfinite(matrix)):
        raise ValueError("Embedding matrix contains NaN or infinite values.")
    return matrix


class PredictionService:
    """Lazy, verified inference service for Phase 3 integration."""

    def __init__(
        self,
        artifact_path: str | Path,
        *,
        trusted_root: str | Path,
        expected_sha256: str | None = None,
    ) -> None:
        self.artifact_path = Path(artifact_path)
        self.trusted_root = Path(trusted_root)
        self.expected_sha256 = expected_sha256
        self._loaded: LoadedModel | None = None

    @property
    def model(self) -> LoadedModel:
        if self._loaded is None:
            self._loaded = load_model_artifact(
                self.artifact_path,
                trusted_root=self.trusted_root,
                expected_sha256=self.expected_sha256,
            )
        return self._loaded

    def predict(self, vector: np.ndarray, *, top_k: int = 3) -> Prediction:
        dimension = self.model.metadata.feature_dimension
        return self.model.predict(validate_feature_vector(vector, dimension), top_k=top_k)

    def predict_batch(self, vectors: np.ndarray, *, top_k: int = 3) -> list[Prediction]:
        return self.model.predict_many(vectors, top_k=top_k)

    def describe(self) -> dict[str, Any]:
        return {
            "algorithm": self.model.metadata.algorithm,
            "classes": list(self.model.metadata.classes),
            "feature_dimension": self.model.metadata.feature_dimension,
            "embedding": dict(self.model.metadata.embedding),
            "dataset_version": self.model.metadata.dataset_version,
            "artifact_sha256": self.model.metadata.sha256,
            "trusted_root": str(self.trusted_root),
            "notes": list(self.model.metadata.notes),
        }

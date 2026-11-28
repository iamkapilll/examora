"""Model artifact persistence plus PostgreSQL metadata registration.

Artifacts are written under ``backend/model-artifacts`` (ignored by Git). The
database stores the relative path, SHA-256, size, algorithm, hyperparameters,
embedding provenance, dataset version, metrics, and evaluation JSON. Loading a
registered model verifies the hash before Joblib unpickles anything.

Deletion and retraining:

* Delete a row and its local artifact with :func:`delete_model`. This does not
  touch the dataset.
* Retrain by running the CLI again. A new version string is allocated; the old
  row remains available unless it is explicitly archived or deleted.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ml.config import get_ml_settings
from app.ml.predict import (
    ArtifactError,
    LoadedModel,
    load_model_artifact,
    save_model_artifact,
)
from app.ml.train import TrainingResult
from app.ml.tune import TuningResult
from app.ml.utils import safe_slug, utc_now_iso
from app.models.ml_model import MLModel, MLModelStatus


def row_to_dict(row: MLModel) -> dict[str, Any]:
    """Serialize a model row for the admin API without loading the artifact."""

    return {
        "id": str(row.id),
        "name": row.name,
        "version": row.version,
        "algorithm": row.algorithm,
        "status": row.status.value if isinstance(row.status, MLModelStatus) else str(row.status),
        "artifact_path": row.artifact_path,
        "artifact_sha256": row.artifact_sha256,
        "artifact_size_bytes": row.artifact_size_bytes,
        "embedding_backend": row.embedding_backend,
        "embedding_model": row.embedding_model,
        "embedding_dimension": row.embedding_dimension,
        "dataset_version": row.dataset_version,
        "training_sample_count": row.training_sample_count,
        "feature_dimension": row.feature_dimension,
        "hyperparameters": row.hyperparameters,
        "metrics": row.metrics,
        "evaluation_available": row.evaluation is not None,
        "training_metadata": row.training_metadata,
        "notes": row.notes,
        "is_active": row.is_active,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def list_models(database: Session, *, limit: int = 50) -> list[MLModel]:
    """Return newest registered models first."""

    statement = select(MLModel).order_by(MLModel.created_at.desc()).limit(max(1, limit))
    return list(database.scalars(statement).all())


def get_model(database: Session, model_id: UUID | str) -> MLModel | None:
    """Look up one model row by UUID."""

    return database.get(MLModel, model_id)


def next_version(database: Session, name: str) -> str:
    """Allocate a simple monotonic version for a model name."""

    existing = database.scalars(select(MLModel).where(MLModel.name == name)).all()
    return f"1.0.{len(existing) + 1}"


def _result_payload(
    result: TrainingResult | TuningResult,
) -> tuple[Any, dict[str, Any], dict[str, Any], dict[str, Any]]:
    if isinstance(result, TuningResult):
        model = result.best_model
        metrics = {
            "train": result.train_metrics,
            "validation": result.validation_metrics,
            "test": result.test_metrics,
            "best_cv_score": result.best_cv_score,
            "best_parameters": result.best_parameters,
            "candidates_evaluated": result.candidates_evaluated,
        }
        training_metadata = {
            "seed": result.best_model.seed,
            "split": result.split.to_dict(),
            "cv_strategy": result.cv_strategy,
            "cv_folds": result.cv_folds,
            "search_seconds": result.search_seconds,
            "overfitting": result.overfitting,
            "generated_at": result.generated_at,
        }
        embedding = result.embedding_info
        dataset_version = result.dataset_version
    else:
        model = result.model
        metrics = dict(result.metrics)
        training_metadata = {
            "seed": result.seed,
            "split": result.split.to_dict(),
            "cross_validation": result.cross_validation,
            "overfitting": result.overfitting,
            "generated_at": result.generated_at,
        }
        embedding = result.embedding_info
        dataset_version = result.dataset_version
    if not embedding:
        embedding = {"backend": "unknown", "name": "unknown", "dimension": model.feature_dimension}
    return (
        model,
        metrics,
        training_metadata,
        {
            "embedding": embedding,
            "dataset_version": dataset_version,
        },
    )


def save_and_register(
    database: Session,
    result: TrainingResult | TuningResult,
    *,
    name: str,
    version: str | None = None,
    evaluation: dict[str, Any] | None = None,
    notes: list[str] | None = None,
) -> MLModel:
    """Serialize the fitted pipeline and insert a metadata row."""

    settings = get_ml_settings()
    settings.ensure_directories()
    model, metrics, training_metadata, provenance = _result_payload(result)
    slug = safe_slug(name)
    resolved_version = version or next_version(database, name)
    timestamp = utc_now_iso().replace(":", "").replace("-", "").replace(".", "")
    filename = f"{slug}-{safe_slug(resolved_version)}-{timestamp}.joblib"
    artifact = save_model_artifact(
        model,
        settings.artifacts_dir / "models" / filename,
        embedding_info=provenance["embedding"],
        dataset_version=provenance["dataset_version"],
        evaluation=evaluation,
        notes=notes or [],
        artifact_root=settings.artifacts_dir,
    )
    embedding = provenance["embedding"]
    row = MLModel(
        name=name,
        version=resolved_version,
        algorithm=model.algorithm,
        status=MLModelStatus.EVALUATED if evaluation is not None else MLModelStatus.TRAINED,
        artifact_path=artifact["relative_path"],
        artifact_sha256=artifact["sha256"],
        artifact_size_bytes=artifact["size_bytes"],
        embedding_backend=str(embedding.get("backend", "unknown")),
        embedding_model=str(embedding.get("name", "unknown")),
        embedding_dimension=int(embedding.get("dimension", model.feature_dimension)),
        dataset_version=str(provenance["dataset_version"]),
        training_sample_count=int(model.sample_count),
        feature_dimension=int(model.feature_dimension),
        hyperparameters=dict(model.parameters),
        metrics=metrics,
        evaluation=evaluation,
        training_metadata=training_metadata,
        notes=" ".join(notes or []),
    )
    database.add(row)
    database.commit()
    database.refresh(row)
    return row


def attach_evaluation(
    database: Session,
    row: MLModel,
    evaluation: dict[str, Any],
) -> MLModel:
    """Store a measured evaluation report on an existing model row."""

    row.evaluation = evaluation
    row.status = MLModelStatus.EVALUATED
    database.add(row)
    database.commit()
    database.refresh(row)
    return row


def load_registered_model(
    database: Session,
    model_id: UUID | str,
) -> tuple[MLModel, LoadedModel]:
    """Load a registered artifact after verifying its path and SHA-256."""

    row = get_model(database, model_id)
    if row is None:
        raise ArtifactError("Registered model was not found.")
    settings = get_ml_settings()
    path = settings.artifacts_dir / row.artifact_path
    loaded = load_model_artifact(
        path,
        trusted_root=settings.artifacts_dir,
        expected_sha256=row.artifact_sha256,
    )
    return row, loaded


def delete_model(
    database: Session,
    model_id: UUID | str,
    *,
    remove_artifact: bool = True,
) -> bool:
    """Delete a metadata row and, optionally, its local artifact files."""

    row = get_model(database, model_id)
    if row is None:
        return False
    if remove_artifact:
        settings = get_ml_settings()
        candidate = (settings.artifacts_dir / row.artifact_path).resolve()
        root = settings.artifacts_dir.resolve()
        if candidate.is_relative_to(root):
            for path in (
                candidate,
                candidate.with_suffix(".metadata.json"),
            ):
                if path.is_file():
                    path.unlink()
    database.delete(row)
    database.commit()
    return True


def archive_model(database: Session, row: MLModel) -> MLModel:
    """Mark a model as archived without deleting its artifact."""

    row.status = MLModelStatus.ARCHIVED
    row.is_active = False
    database.add(row)
    database.commit()
    database.refresh(row)
    return row


def artifact_exists(row: MLModel) -> bool:
    """Check the local artifact without opening it."""

    settings = get_ml_settings()
    return (settings.artifacts_dir / row.artifact_path).is_file()


def artifact_directory() -> Path:
    """Return the configured artifact root for documentation and diagnostics."""

    return get_ml_settings().artifacts_dir

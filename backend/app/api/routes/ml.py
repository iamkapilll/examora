"""Admin-only ML metadata endpoints.

These endpoints read stored metadata and lightweight local status. They never
start training, load a model artifact, or expose a public facial-identification
route. Inference stays inside the internal service used by Phase 3.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.dependencies.auth import Database
from app.dependencies.roles import AdminUser
from app.ml.config import get_ml_settings
from app.ml.dataset import inspect_dataset_status
from app.ml.embeddings import embedding_backend_status
from app.ml.model_registry import get_model, list_models, row_to_dict
from app.ml.train import algorithm_catalog
from app.models.ml_model import MLModel
from app.schemas.ml import (
    MLEvaluationResponse,
    MLModelDetail,
    MLModelListResponse,
    MLModelSummary,
    MLStatusResponse,
)

router = APIRouter(prefix="/ml", tags=["machine learning"])


@router.get("/status", response_model=MLStatusResponse)
def get_ml_status(_user: AdminUser, database: Database) -> MLStatusResponse:
    settings = get_ml_settings()
    embedding = embedding_backend_status(settings)
    dataset = inspect_dataset_status(
        settings.default_dataset_dir,
        min_samples_per_class=settings.min_samples_per_class,
        min_classes=settings.min_classes,
    )
    dataset.pop("data_dir", None)
    model_count = int(database.scalar(select(func.count()).select_from(MLModel)) or 0)
    latest = database.scalar(select(MLModel).order_by(MLModel.created_at.desc()).limit(1))
    warnings = list(embedding.get("warnings", []))
    if not dataset.get("is_usable"):
        warnings.append(
            "No usable local dataset is configured. Train with the CLI on consented "
            "or clearly labeled synthetic data."
        )
    if model_count == 0:
        warnings.append(
            "No models are registered yet. Run the training CLI; training never runs "
            "inside an API request."
        )
    return MLStatusResponse(
        phase="2",
        embedding=embedding,
        dataset=dataset,
        artifacts={
            "models_dir_exists": settings.models_dir.is_dir(),
            "reports_dir_exists": settings.reports_dir.is_dir(),
            "report_count": (
                len(list(settings.reports_dir.rglob("*.json")))
                if settings.reports_dir.is_dir()
                else 0
            ),
        },
        algorithms=algorithm_catalog(),
        thresholds={
            "cosine": settings.verification_threshold,
            "euclidean": settings.verification_distance_threshold,
            "margin": settings.verification_margin,
            "inconclusive_band": settings.inconclusive_band,
        },
        model_count=model_count,
        latest_model=MLModelSummary.model_validate(row_to_dict(latest)) if latest else None,
        warnings=warnings,
    )


@router.get("/models", response_model=MLModelListResponse)
def get_models(
    _user: AdminUser,
    database: Database,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> MLModelListResponse:
    rows = list_models(database, limit=limit)
    total = int(database.scalar(select(func.count()).select_from(MLModel)) or 0)
    return MLModelListResponse(
        models=[MLModelSummary.model_validate(row_to_dict(row)) for row in rows],
        total=total,
    )


@router.get("/models/{model_id}", response_model=MLModelDetail)
def get_model_detail(model_id: UUID, _user: AdminUser, database: Database) -> MLModelDetail:
    row = get_model(database, model_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found.")
    return MLModelDetail.model_validate(row_to_dict(row))


@router.get("/models/{model_id}/evaluation", response_model=MLEvaluationResponse)
def get_model_evaluation(
    model_id: UUID,
    _user: AdminUser,
    database: Database,
) -> MLEvaluationResponse:
    row = get_model(database, model_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found.")
    if row.evaluation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No evaluation has been recorded for this model.",
        )
    return MLEvaluationResponse(
        model_id=row.id,
        name=row.name,
        version=row.version,
        algorithm=row.algorithm,
        evaluation=row.evaluation,
        created_at=row.created_at,
    )

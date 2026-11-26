"""Response schemas for the admin-only Phase 2 ML endpoints."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class MLModelSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    version: str
    algorithm: str
    status: str
    artifact_path: str
    artifact_sha256: str
    artifact_size_bytes: int
    embedding_backend: str
    embedding_model: str
    embedding_dimension: int
    dataset_version: str
    training_sample_count: int
    feature_dimension: int
    evaluation_available: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class MLModelDetail(MLModelSummary):
    hyperparameters: dict[str, Any]
    metrics: dict[str, Any]
    training_metadata: dict[str, Any]
    notes: str


class MLModelListResponse(BaseModel):
    models: list[MLModelSummary]
    total: int


class MLEvaluationResponse(BaseModel):
    model_id: UUID
    name: str
    version: str
    algorithm: str
    evaluation: dict[str, Any]
    created_at: datetime


class MLStatusResponse(BaseModel):
    phase: str
    embedding: dict[str, Any]
    dataset: dict[str, Any]
    artifacts: dict[str, Any]
    algorithms: list[dict[str, Any]]
    thresholds: dict[str, float]
    model_count: int
    latest_model: MLModelSummary | None
    warnings: list[str]

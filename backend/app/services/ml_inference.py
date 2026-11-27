"""Internal ML inference service for Phase 3.

This module intentionally has no FastAPI router. Phase 3 capture code can call it
inside a trusted worker process after enrollment templates are available. It is
not a public facial-identification API and must never be wired to a student-facing
endpoint without consent, review, and the safeguards described in the docs.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.ml.model_registry import load_registered_model
from app.ml.predict import Prediction, PredictionService, validate_feature_vector
from app.ml.verification import (
    EnrollmentTemplate,
    IdentificationResult,
    VerificationResult,
    identify_probe,
    verify_claimed_identity,
)


class SyntheticEmbeddingError(RuntimeError):
    """Raised when a synthetic model is used for biometric decisions."""


def ensure_biometric_embedding(
    embedding: dict[str, Any],
    *,
    allow_synthetic: bool = False,
    operation: str = "verification",
) -> None:
    """Refuse synthetic descriptors for real identity decisions.

    The synthetic backend exists for tests, notebooks, and pipeline demos. Its
    vectors carry no facial identity information, so silently using them for
    verification or identification would produce meaningless decisions. Callers
    must opt in explicitly with ``allow_synthetic=True`` for a labeled demo.
    """

    backend = str(embedding.get("backend", "")).strip().lower()
    name = str(embedding.get("name", "")).strip().lower()
    if (backend == "synthetic" or "synthetic" in name) and not allow_synthetic:
        raise SyntheticEmbeddingError(
            f"Refusing {operation}: this model uses synthetic descriptors, which "
            "carry no biometric identity information. Use allow_synthetic=True only "
            "for a clearly labeled non-biometric demonstration."
        )


class InternalMLInferenceService:
    """Verified artifact loading plus internal prediction/verification helpers."""

    def __init__(self, database: Session) -> None:
        self.database = database

    def describe(self, model_id: UUID | str) -> dict[str, Any]:
        row, loaded = load_registered_model(self.database, model_id)
        return {
            "model_id": str(row.id),
            "name": row.name,
            "version": row.version,
            "algorithm": row.algorithm,
            "artifact_sha256": row.artifact_sha256,
            "embedding": loaded.metadata.embedding,
            "feature_dimension": loaded.metadata.feature_dimension,
            "classes": list(loaded.metadata.classes),
        }

    def predict(
        self,
        model_id: UUID | str,
        vector: Any,
        *,
        top_k: int = 3,
    ) -> Prediction:
        _row, loaded = load_registered_model(self.database, model_id)
        validated = validate_feature_vector(vector, loaded.metadata.feature_dimension)
        return loaded.predict(validated)

    def verify(
        self,
        model_id: UUID | str,
        probe: Any,
        claimed_subject: str,
        templates: dict[str, EnrollmentTemplate],
        *,
        metric: str = "cosine",
        threshold: float | None = None,
        allow_synthetic: bool = False,
    ) -> VerificationResult:
        _row, loaded = load_registered_model(self.database, model_id)
        ensure_biometric_embedding(
            loaded.metadata.embedding,
            allow_synthetic=allow_synthetic,
            operation="verification",
        )
        validated = validate_feature_vector(probe, loaded.metadata.feature_dimension)
        return verify_claimed_identity(
            validated,
            claimed_subject,
            templates,
            metric=metric,
            threshold=threshold,
        )

    def identify(
        self,
        model_id: UUID | str,
        probe: Any,
        templates: dict[str, EnrollmentTemplate],
        *,
        metric: str = "cosine",
        threshold: float | None = None,
        allow_synthetic: bool = False,
    ) -> IdentificationResult:
        _row, loaded = load_registered_model(self.database, model_id)
        ensure_biometric_embedding(
            loaded.metadata.embedding,
            allow_synthetic=allow_synthetic,
            operation="identification",
        )
        validated = validate_feature_vector(probe, loaded.metadata.feature_dimension)
        return identify_probe(validated, templates, metric=metric, threshold=threshold)

    @staticmethod
    def prediction_service(
        artifact_path: str,
        *,
        trusted_root: str,
        expected_sha256: str | None = None,
    ) -> PredictionService:
        """Build a service directly when a registry row is not required."""

        return PredictionService(
            artifact_path,
            trusted_root=trusted_root,
            expected_sha256=expected_sha256,
        )

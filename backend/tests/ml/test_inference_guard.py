"""Synthetic embeddings must never silently drive identity decisions."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from app.ml.verification import VALID_STATUSES, templates_from_batch
from app.services.ml_inference import (
    InternalMLInferenceService,
    SyntheticEmbeddingError,
    ensure_biometric_embedding,
)

SYNTHETIC = {
    "name": "examora-synthetic-descriptor",
    "backend": "synthetic",
}
REAL = {"name": "SFace 2021dec", "backend": "sface"}


def test_synthetic_embedding_is_rejected_by_default():
    with pytest.raises(SyntheticEmbeddingError, match="synthetic descriptors"):
        ensure_biometric_embedding(SYNTHETIC)


def test_synthetic_embedding_can_be_allowed_only_explicitly():
    ensure_biometric_embedding(SYNTHETIC, allow_synthetic=True)


def test_real_embedding_does_not_need_an_override():
    ensure_biometric_embedding(REAL)


def test_internal_verification_and_identification_block_synthetic(monkeypatch):
    loaded = SimpleNamespace(
        metadata=SimpleNamespace(
            embedding=SYNTHETIC,
            feature_dimension=3,
        )
    )
    monkeypatch.setattr(
        "app.services.ml_inference.load_registered_model",
        lambda _database, _model_id: (None, loaded),
    )
    service = InternalMLInferenceService(database=None)  # type: ignore[arg-type]
    templates = templates_from_batch(
        np.eye(3, dtype=np.float32),
        np.array(["subject-a", "subject-b", "subject-c"], dtype=object),
    )
    probe = np.array([1.0, 0.0, 0.0], dtype=np.float32)

    with pytest.raises(SyntheticEmbeddingError, match="verification"):
        service.verify("model-id", probe, "subject-a", templates)
    with pytest.raises(SyntheticEmbeddingError, match="identification"):
        service.identify("model-id", probe, templates)

    verification = service.verify(
        "model-id", probe, "subject-a", templates, allow_synthetic=True
    )
    identification = service.identify(
        "model-id", probe, templates, allow_synthetic=True
    )
    assert verification.status in VALID_STATUSES
    assert identification.status in {
        "identified",
        "unknown_identity",
        "inconclusive",
    }

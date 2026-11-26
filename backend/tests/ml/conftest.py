"""Shared fixtures for the Phase 2 ML test suite."""

from __future__ import annotations

import numpy as np
import pytest

from app.ml.config import get_ml_settings
from app.ml.dataset import generate_synthetic_dataset, generate_synthetic_embeddings
from app.ml.embeddings import EmbeddingBatch
from app.ml.train import FeatureSet, split_feature_set
from app.ml.types import EmbeddingModelInfo
from app.services.admin import create_admin


@pytest.fixture
def ml_settings(tmp_path, monkeypatch):
    """Point ML paths at a temporary directory and clear the settings cache."""

    monkeypatch.setenv("ML_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ML_ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setenv("ML_EMBEDDING_BACKEND", "synthetic")
    get_ml_settings.cache_clear()
    settings = get_ml_settings()
    settings.ensure_directories()
    yield settings
    get_ml_settings.cache_clear()


@pytest.fixture
def synthetic_dataset(tmp_path):
    """A small, clearly labeled non-biometric image dataset."""

    root = tmp_path / "synthetic-dataset"
    generate_synthetic_dataset(
        root,
        subjects=4,
        sessions_per_subject=3,
        samples_per_session=2,
        image_size=80,
        seed=9,
    )
    return root


@pytest.fixture
def feature_set():
    """Clustered synthetic embeddings with many capture sessions."""

    dataset = generate_synthetic_embeddings(
        subjects=5,
        sessions_per_subject=10,
        samples_per_session=3,
        dimension=16,
        seed=11,
    )
    return FeatureSet(
        vectors=dataset.vectors,
        labels=dataset.labels,
        groups=dataset.groups,
        sample_ids=dataset.sample_ids,
    )


@pytest.fixture
def embedding_batch(feature_set):
    info = EmbeddingModelInfo(
        name="examora-synthetic-descriptor",
        version="test",
        dimension=16,
        license="test/demo only",
        source_url="local",
        backend="synthetic",
    )
    return EmbeddingBatch(
        vectors=feature_set.vectors,
        labels=feature_set.labels,
        groups=feature_set.groups,
        sample_ids=feature_set.sample_ids,
        info=info,
    )


@pytest.fixture
def feature_split(feature_set):
    return split_feature_set(
        feature_set,
        test_size=0.2,
        validation_size=0.2,
        seed=42,
        min_samples_per_class=3,
    )


@pytest.fixture
def admin_client(client, database_session):
    """A signed-in administrator client."""

    create_admin(
        database_session,
        "ML Admin",
        "ml-admin@example.com",
        "Secure-admin-password-2026",
    )
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "ml-admin@example.com", "password": "Secure-admin-password-2026"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    return client


@pytest.fixture
def known_vectors():
    """Two well-separated synthetic identities with three samples each."""

    rng = np.random.default_rng(5)
    first = rng.normal(0.0, 0.02, (3, 8)).astype(np.float32) + np.array(
        [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float32
    )
    second = rng.normal(0.0, 0.02, (3, 8)).astype(np.float32) + np.array(
        [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float32
    )
    return {"subject-a": first, "subject-b": second}

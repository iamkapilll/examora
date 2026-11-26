"""Artifact serialization, integrity, and internal prediction tests."""

from __future__ import annotations

import numpy as np
import pytest

from app.ml.predict import (
    ArtifactError,
    ArtifactIntegrityError,
    PredictionService,
    UntrustedArtifactError,
    load_model_artifact,
    save_model_artifact,
    sha256_file,
    validate_feature_matrix,
    validate_feature_vector,
)
from app.ml.train import train_model


def _save(tmp_path, feature_set, feature_split):
    train, _validation, _test = feature_split.subset(feature_set)
    model = train_model(train, "knn", seed=2)
    artifact_root = tmp_path / "artifacts"
    path = artifact_root / "models" / "test-model.joblib"
    info = save_model_artifact(
        model,
        path,
        embedding_info={"backend": "synthetic", "name": "test", "dimension": 16},
        dataset_version="dataset-v1",
        evaluation={"test": {"accuracy": 0.5}},
        notes=["Synthetic test artifact."],
        artifact_root=artifact_root,
    )
    return model, artifact_root, path, info


def test_save_and_load_artifact_roundtrip(tmp_path, feature_set, feature_split):
    model, root, path, info = _save(tmp_path, feature_set, feature_split)
    assert path.is_file()
    assert path.with_suffix(".metadata.json").is_file()
    assert info["sha256"] == sha256_file(path)
    loaded = load_model_artifact(path, trusted_root=root, expected_sha256=info["sha256"])
    assert loaded.metadata.algorithm == "knn"
    assert loaded.metadata.feature_dimension == 16
    assert loaded.metadata.dataset_version == "dataset-v1"
    prediction = loaded.predict(feature_set.vectors[0])
    assert prediction.predicted_subject in model.classes
    assert prediction.top_k
    assert prediction.confidence is not None


def test_hash_mismatch_is_rejected(tmp_path, feature_set, feature_split):
    _model, root, path, _info = _save(tmp_path, feature_set, feature_split)
    with pytest.raises(ArtifactIntegrityError):
        load_model_artifact(path, trusted_root=root, expected_sha256="0" * 64)


def test_untrusted_path_is_rejected(tmp_path, feature_set, feature_split):
    _model, root, path, _info = _save(tmp_path, feature_set, feature_split)
    outside = tmp_path / "outside"
    outside.mkdir()
    copied = outside / "copy.joblib"
    copied.write_bytes(path.read_bytes())
    with pytest.raises(UntrustedArtifactError):
        load_model_artifact(copied, trusted_root=root)


def test_non_joblib_extension_is_rejected(tmp_path):
    candidate = tmp_path / "model.pkl"
    candidate.write_bytes(b"x")
    with pytest.raises(ArtifactError):
        load_model_artifact(candidate, trusted_root=tmp_path)


def test_dimension_and_non_finite_inputs_are_rejected():
    with pytest.raises(ValueError):
        validate_feature_vector(np.zeros(4, dtype=np.float32), 8)
    with pytest.raises(ValueError):
        validate_feature_vector(np.full(8, np.nan, dtype=np.float32), 8)
    with pytest.raises(ValueError):
        validate_feature_matrix(np.zeros((0, 8), dtype=np.float32), 8)


def test_prediction_service_loads_lazily(tmp_path, feature_set, feature_split):
    _model, root, path, info = _save(tmp_path, feature_set, feature_split)
    service = PredictionService(path, trusted_root=root, expected_sha256=info["sha256"])
    assert service._loaded is None
    prediction = service.predict(feature_set.vectors[1], top_k=2)
    assert prediction.predicted_subject
    assert len(prediction.top_k) <= 2
    assert service._loaded is not None
    description = service.describe()
    assert description["feature_dimension"] == 16


def test_tampered_artifact_is_rejected_by_hash(tmp_path, feature_set, feature_split):
    _model, root, path, info = _save(tmp_path, feature_set, feature_split)
    path.write_bytes(path.read_bytes() + b"tamper")
    with pytest.raises(ArtifactIntegrityError):
        load_model_artifact(path, trusted_root=root, expected_sha256=info["sha256"])

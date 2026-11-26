"""Model registry persistence and trusted artifact loading tests."""

from __future__ import annotations

import pytest

from app.ml.model_registry import (
    archive_model,
    artifact_exists,
    attach_evaluation,
    delete_model,
    get_model,
    list_models,
    load_registered_model,
    row_to_dict,
    save_and_register,
)
from app.ml.predict import ArtifactIntegrityError
from app.ml.train import train_and_evaluate
from app.models.ml_model import MLModelStatus


@pytest.fixture
def registered_model(database_session, ml_settings, feature_set):
    result = train_and_evaluate(
        feature_set,
        "knn",
        seed=6,
        test_size=0.2,
        validation_size=0.2,
        min_samples_per_class=3,
        data_source="synthetic",
    )
    row = save_and_register(
        database_session,
        result,
        name="registry-test",
        evaluation={"test": {"accuracy": 0.5}, "note": "measured"},
        notes=["Synthetic fixture."],
    )
    return row, result


def test_registered_model_has_provenance(registered_model, database_session):
    row, result = registered_model
    assert row.algorithm == "knn"
    assert row.status == MLModelStatus.EVALUATED
    assert row.artifact_sha256
    assert row.artifact_size_bytes > 0
    assert row.feature_dimension == result.model.feature_dimension
    assert row.training_sample_count == result.model.sample_count
    assert row.evaluation["test"]["accuracy"] == 0.5
    assert row_to_dict(row)["evaluation_available"] is True


def test_list_and_get_registered_model(registered_model, database_session):
    row, _result = registered_model
    rows = list_models(database_session)
    assert rows
    assert get_model(database_session, row.id) is not None
    assert row_to_dict(rows[0])["name"] == "registry-test"


def test_load_registered_model_verifies_hash(registered_model, database_session):
    row, _result = registered_model
    loaded_row, loaded = load_registered_model(database_session, row.id)
    assert loaded_row.id == row.id
    assert loaded.metadata.algorithm == "knn"
    assert loaded.metadata.sha256 == row.artifact_sha256


def test_hash_mismatch_blocks_loading(registered_model, database_session):
    row, _result = registered_model
    row.artifact_sha256 = "0" * 64
    database_session.add(row)
    database_session.commit()
    with pytest.raises(ArtifactIntegrityError):
        load_registered_model(database_session, row.id)


def test_attach_evaluation_and_archive(registered_model, database_session):
    row, _result = registered_model
    attach_evaluation(database_session, row, {"test": {"accuracy": 0.9}})
    assert row.evaluation["test"]["accuracy"] == 0.9
    archive_model(database_session, row)
    assert row.status == MLModelStatus.ARCHIVED
    assert row.is_active is False


def test_delete_model_removes_artifact(registered_model, database_session, ml_settings):
    row, _result = registered_model
    artifact_path = ml_settings.artifacts_dir / row.artifact_path
    assert artifact_exists(row)
    assert artifact_path.is_file()
    assert delete_model(database_session, row.id) is True
    assert not artifact_path.is_file()
    assert get_model(database_session, row.id) is None
    assert delete_model(database_session, row.id) is False

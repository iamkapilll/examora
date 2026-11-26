"""Training, comparison, and leakage-guard tests."""

from __future__ import annotations

import numpy as np
import pytest

from app.ml.dataset import InsufficientDataError
from app.ml.train import (
    Algorithm,
    FeatureSet,
    algorithm_catalog,
    build_pipeline,
    compare_algorithms,
    cross_validate_model,
    normalize_algorithm,
    overfitting_analysis,
    split_feature_set,
    train_and_evaluate,
    train_final_model,
    train_model,
)


def test_algorithm_catalog_lists_the_four_requested_models():
    catalog = algorithm_catalog()
    keys = {entry["key"] for entry in catalog}
    assert keys == {"knn", "svm", "random_forest", "logistic_regression"}
    assert all(entry["description"] for entry in catalog)


def test_pipeline_contains_scaler_and_estimator():
    pipeline = build_pipeline(Algorithm.KNN, seed=7)
    assert list(pipeline.named_steps) == ["scaler", "kneighborsclassifier"]
    with pytest.raises(ValueError):
        normalize_algorithm("neural-network-from-scratch")


def test_session_split_is_disjoint_and_complete(feature_set):
    split = split_feature_set(feature_set, seed=42, min_samples_per_class=3)
    assert set(split.train_sessions).isdisjoint(split.validation_sessions)
    assert set(split.train_sessions).isdisjoint(split.test_sessions)
    assert set(split.validation_sessions).isdisjoint(split.test_sessions)
    assert (
        len(split.train_indices)
        + len(split.validation_indices)
        + len(split.test_indices)
        == len(feature_set)
    )


def test_split_requires_three_sessions():
    features = FeatureSet(
        vectors=np.zeros((4, 8), dtype=np.float32),
        labels=np.asarray(["a", "a", "b", "b"], dtype=object),
        groups=np.asarray(["s1", "s1", "s2", "s2"], dtype=object),
        sample_ids=["1", "2", "3", "4"],
    )
    with pytest.raises(InsufficientDataError):
        split_feature_set(features)


@pytest.mark.parametrize("algorithm", ["knn", "svm", "random_forest", "logistic_regression"])
def test_each_algorithm_trains_and_scores(feature_set, algorithm):
    result = train_and_evaluate(
        feature_set,
        algorithm,
        seed=13,
        test_size=0.2,
        validation_size=0.2,
        min_samples_per_class=3,
        data_source="synthetic",
    )
    assert result.model.algorithm == algorithm
    assert 0.0 <= result.metrics["test"]["accuracy"] <= 1.0
    assert 0.0 <= result.metrics["test"]["f1_macro"] <= 1.0
    assert result.model.training_seconds >= 0.0
    assert result.model.feature_dimension == feature_set.vectors.shape[1]
    assert any("synthetic" in note.lower() for note in result.notes)


def test_cross_validation_is_session_aware(feature_set, feature_split):
    train, _validation, _test = feature_split.subset(feature_set)
    result = cross_validate_model(build_pipeline("knn", seed=3), train, cv_folds=3, seed=3)
    assert result["available"] is True
    assert result["folds"] >= 2
    assert 0.0 <= result["accuracy_mean"] <= 1.0


def test_compare_algorithms_returns_measured_rows(feature_set):
    rows = compare_algorithms(
        feature_set,
        ["knn", "logistic_regression"],
        seed=5,
        test_size=0.2,
        validation_size=0.2,
        min_samples_per_class=3,
    )
    assert len(rows) == 2
    assert all(row["status"] == "trained" for row in rows)
    assert all(0.0 <= row["test_accuracy"] <= 1.0 for row in rows)


def test_final_refit_uses_train_and_validation(feature_set, feature_split):
    model = train_final_model(feature_set, feature_split, "knn", seed=9)
    expected = len(feature_split.train_indices) + len(feature_split.validation_indices)
    assert model.sample_count == expected
    assert model.predict(feature_set.vectors[:2]).shape == (2,)


def test_overfitting_analysis_labels_are_explainable():
    assert overfitting_analysis(0.5, 0.45)["status"] == "possible_underfitting"
    assert overfitting_analysis(0.99, 0.6)["status"] == "possible_overfitting"
    assert overfitting_analysis(0.9, 0.78)["status"] == "high_generalization_gap"
    assert overfitting_analysis(0.9, 0.86)["status"] == "reasonable_fit"


def test_train_model_rejects_unknown_algorithm(feature_set):
    with pytest.raises(ValueError):
        train_model(feature_set, "magic")

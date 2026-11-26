"""Metric, report, and calibration tests with measured values only."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from app.ml.evaluate import (
    classification_metrics,
    compute_eer,
    evaluate_trained_model,
    measure_inference_latency,
    open_set_error_rates,
    roc_auc_ovr,
    verification_metrics,
    write_evaluation_report,
)
from app.ml.train import train_model


def test_classification_metrics_are_computed_from_predictions():
    metrics = classification_metrics(
        ["a", "a", "b", "b"],
        ["a", "b", "b", "b"],
        labels=["a", "b"],
    )
    assert metrics["accuracy"] == 0.75
    assert metrics["confusion_matrix"] == [[1, 1], [0, 2]]
    assert metrics["per_class"]["a"]["recall"] == 0.5
    assert metrics["per_class"]["b"]["precision"] == 2 / 3


def test_open_set_error_rates_treat_other_subjects_as_impostors():
    rates = open_set_error_rates(
        ["a", "a", "b", "b"],
        ["a", "b", "b", "b"],
        labels=["a", "b"],
    )
    assert rates["per_class"]["a"]["far"] == 0.0
    assert rates["per_class"]["a"]["frr"] == 0.5
    assert rates["per_class"]["b"]["far"] == 0.5
    assert rates["per_class"]["b"]["frr"] == 0.0
    assert rates["far_macro"] == 0.25
    assert rates["frr_macro"] == 0.25


def test_verification_metrics_and_eer_use_score_direction():
    genuine = [0.9, 0.85, 0.7]
    impostor = [0.2, 0.3, 0.4]
    at_threshold = verification_metrics(genuine, impostor, threshold=0.6, metric="cosine")
    assert at_threshold["far"] == 0.0
    assert at_threshold["frr"] == 0.0
    assert at_threshold["roc_auc"] == 1.0

    eer = compute_eer(genuine, impostor, metric="cosine")
    assert eer["available"] is True
    assert 0.0 <= eer["eer"] <= 0.5

    distance = verification_metrics([0.2, 0.3], [1.2, 1.4], threshold=0.8, metric="euclidean")
    assert distance["far"] == 0.0
    assert distance["frr"] == 0.0


def test_verification_metrics_requires_both_score_sets():
    result = verification_metrics([], [0.1], threshold=0.5)
    assert result["available"] is False
    assert result["reason"]


def test_roc_auc_is_unavailable_when_a_class_is_missing():
    probabilities = np.asarray([[0.8, 0.2], [0.7, 0.3]])
    result = roc_auc_ovr(["a", "a"], probabilities, ["a", "b"])
    assert result["available"] is False
    assert "missing" in result["reason"].lower()


def test_evaluate_trained_model_writes_real_report_files(feature_set, feature_split, tmp_path):
    train, _validation, _test = feature_split.subset(feature_set)
    model = train_model(train, "knn", seed=4)
    output_dir = tmp_path / "report"
    report = evaluate_trained_model(
        model,
        feature_set,
        feature_split,
        repeats=3,
        output_dir=output_dir,
        dataset_version="synthetic-v1",
        embedding_info={"backend": "synthetic", "dimension": 16},
        notes=["Synthetic non-biometric demonstration."],
    )
    assert 0.0 <= report.test["accuracy"] <= 1.0
    assert report.test["sample_count"] == len(feature_split.test_indices)
    assert report.latency["available"] is True
    assert report.error_rates["test"]["far_macro"] is not None
    assert (output_dir / "evaluation.json").is_file()
    assert (output_dir / "confusion_matrix.png").is_file()
    assert (output_dir / "per_class_metrics.csv").is_file()
    payload = json.loads((output_dir / "evaluation.json").read_text(encoding="utf-8"))
    assert payload["dataset_version"] == "synthetic-v1"
    assert "test" in payload


def test_report_serialization_removes_non_finite_values(feature_set, feature_split, tmp_path):
    train, _validation, _test = feature_split.subset(feature_set)
    model = train_model(train, "knn", seed=4)
    report = evaluate_trained_model(model, feature_set, feature_split, repeats=1)
    payload = report.to_dict()
    text = json.dumps(payload, allow_nan=False)
    assert "NaN" not in text


def test_latency_measurement_reports_positive_values(feature_set, feature_split):
    train, _validation, test = feature_split.subset(feature_set)
    model = train_model(train, "knn", seed=4)
    latency = measure_inference_latency(model, test.vectors, repeats=2)
    assert latency["available"] is True
    assert latency["single_probe_ms"] >= 0.0
    assert latency["per_sample_ms"] >= 0.0


def test_write_report_returns_existing_paths(feature_set, feature_split, tmp_path):
    train, _validation, _test = feature_split.subset(feature_set)
    model = train_model(train, "knn", seed=4)
    report = evaluate_trained_model(model, feature_set, feature_split, repeats=1)
    outputs = write_evaluation_report(report, tmp_path / "explicit")
    assert all(Path(path).is_file() for path in outputs.values())

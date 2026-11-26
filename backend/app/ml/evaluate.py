"""Honest evaluation metrics, error rates, and report generation.

Nothing in this module invents a score. Every number comes from predictions made
on a supplied feature split. When a metric cannot be computed (for example ROC-AUC
with one class), the report says so instead of guessing.

Two evaluation views are reported:

* **Identification** - a multiclass classifier chooses among enrolled subjects.
  Accuracy, precision, recall, F1, and the confusion matrix describe that view.
* **Verification** - a probe is compared with one claimed identity. FAR, FRR,
  ROC-AUC, and EER describe that view and require genuine/impostor score pairs.

For an open-set classifier, one-vs-rest FAR/FRR are also reported: a subject is
treated as the positive class and every other subject as an impostor.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    precision_recall_fscore_support,
    roc_auc_score,
    roc_curve,
)

from app.ml.train import FeatureSet, FeatureSplit, TrainedModel, overfitting_analysis
from app.ml.utils import json_safe, utc_now_iso

SUPPORTED_METRICS = ("cosine", "euclidean")


def classification_metrics(
    y_true: np.ndarray | list[str],
    y_pred: np.ndarray | list[str],
    *,
    labels: list[str] | None = None,
) -> dict[str, Any]:
    """Return accuracy, macro/weighted precision-recall-F1, and a confusion matrix."""

    true_values = np.asarray(y_true, dtype=object)
    predicted_values = np.asarray(y_pred, dtype=object)
    if len(true_values) != len(predicted_values):
        raise ValueError("y_true and y_pred must have the same length.")
    if len(true_values) == 0:
        raise ValueError("At least one prediction is required.")

    class_labels = labels or sorted(
        {str(value) for value in np.concatenate([true_values, predicted_values]).tolist()}
    )
    precision, recall, f1, support = precision_recall_fscore_support(
        true_values,
        predicted_values,
        labels=class_labels,
        average=None,
        zero_division=0,
    )
    macro = precision_recall_fscore_support(
        true_values, predicted_values, labels=class_labels, average="macro", zero_division=0
    )
    weighted = precision_recall_fscore_support(
        true_values, predicted_values, labels=class_labels, average="weighted", zero_division=0
    )
    matrix = confusion_matrix(true_values, predicted_values, labels=class_labels)
    row_totals = matrix.sum(axis=1, keepdims=True)
    normalized = np.divide(
        matrix,
        row_totals,
        out=np.zeros_like(matrix, dtype=float),
        where=row_totals != 0,
    )
    per_class = {
        label: {
            "precision": float(precision[index]),
            "recall": float(recall[index]),
            "f1": float(f1[index]),
            "support": int(support[index]),
        }
        for index, label in enumerate(class_labels)
    }
    return {
        "sample_count": int(len(true_values)),
        "labels": class_labels,
        "accuracy": float(accuracy_score(true_values, predicted_values)),
        "precision_macro": float(macro[0]),
        "recall_macro": float(macro[1]),
        "f1_macro": float(macro[2]),
        "precision_weighted": float(weighted[0]),
        "recall_weighted": float(weighted[1]),
        "f1_weighted": float(weighted[2]),
        "per_class": per_class,
        "confusion_matrix": matrix.astype(int).tolist(),
        "confusion_matrix_normalized": normalized.round(6).tolist(),
    }


def open_set_error_rates(
    y_true: np.ndarray | list[str],
    y_pred: np.ndarray | list[str],
    *,
    labels: list[str] | None = None,
) -> dict[str, Any]:
    """Compute one-vs-rest FAR and FRR for a multiclass classifier.

    FAR is the share of impostor samples wrongly accepted as the subject. FRR is
    the share of that subject's genuine samples wrongly assigned elsewhere.
    """

    true_values = np.asarray(y_true, dtype=object)
    predicted_values = np.asarray(y_pred, dtype=object)
    if len(true_values) != len(predicted_values):
        raise ValueError("y_true and y_pred must have the same length.")
    class_labels = labels or sorted({str(value) for value in true_values.tolist()})
    per_class: dict[str, dict[str, Any]] = {}
    far_values: list[float] = []
    frr_values: list[float] = []
    for label in class_labels:
        genuine = true_values == label
        accepted = predicted_values == label
        true_positive = int(np.sum(genuine & accepted))
        false_negative = int(np.sum(genuine & ~accepted))
        false_positive = int(np.sum(~genuine & accepted))
        true_negative = int(np.sum(~genuine & ~accepted))
        far = (
            false_positive / (false_positive + true_negative)
            if (false_positive + true_negative)
            else None
        )
        frr = (
            false_negative / (false_negative + true_positive)
            if (false_negative + true_positive)
            else None
        )
        if far is not None:
            far_values.append(far)
        if frr is not None:
            frr_values.append(frr)
        per_class[label] = {
            "far": far,
            "frr": frr,
            "genuine_count": int(np.sum(genuine)),
            "impostor_count": int(np.sum(~genuine)),
        }
    return {
        "per_class": per_class,
        "far_macro": float(np.mean(far_values)) if far_values else None,
        "frr_macro": float(np.mean(frr_values)) if frr_values else None,
    }


def _accepts(score: float, threshold: float, metric: str) -> bool:
    if metric == "cosine":
        return score >= threshold
    if metric in {"euclidean", "l2"}:
        return score <= threshold
    raise ValueError(f"Unsupported metric: {metric}. Choose from {', '.join(SUPPORTED_METRICS)}.")


def verification_metrics(
    genuine_scores: list[float] | np.ndarray,
    impostor_scores: list[float] | np.ndarray,
    *,
    threshold: float,
    metric: str = "cosine",
) -> dict[str, Any]:
    """Compute FAR, FRR, TAR, balanced accuracy, and ROC-AUC at one threshold."""

    genuine = np.asarray(genuine_scores, dtype=float)
    impostor = np.asarray(impostor_scores, dtype=float)
    if genuine.size == 0 or impostor.size == 0:
        return {
            "available": False,
            "reason": "Both genuine and impostor score pairs are required.",
            "metric": metric,
            "threshold": float(threshold),
        }
    genuine_accepts = np.asarray([_accepts(score, threshold, metric) for score in genuine])
    impostor_accepts = np.asarray([_accepts(score, threshold, metric) for score in impostor])
    far = float(np.mean(impostor_accepts))
    frr = float(np.mean(~genuine_accepts))
    labels = np.concatenate([np.ones(genuine.size), np.zeros(impostor.size)])
    scores = np.concatenate([genuine, impostor])
    if metric in {"euclidean", "l2"}:
        scores = -scores  # ROC-AUC expects higher values to mean "more genuine".
    try:
        auc: float | None = float(roc_auc_score(labels, scores))
    except ValueError:
        auc = None
    return {
        "available": True,
        "metric": metric,
        "threshold": float(threshold),
        "genuine_count": int(genuine.size),
        "impostor_count": int(impostor.size),
        "far": far,
        "frr": frr,
        "tar": 1.0 - frr,
        "balanced_accuracy": 1.0 - (far + frr) / 2.0,
        "roc_auc": auc,
    }


def compute_eer(
    genuine_scores: list[float] | np.ndarray,
    impostor_scores: list[float] | np.ndarray,
    *,
    metric: str = "cosine",
) -> dict[str, Any]:
    """Find the threshold where FAR and FRR are closest (equal error rate)."""

    genuine = np.asarray(genuine_scores, dtype=float)
    impostor = np.asarray(impostor_scores, dtype=float)
    if genuine.size == 0 or impostor.size == 0:
        return {
            "available": False,
            "reason": "Both genuine and impostor score pairs are required.",
            "metric": metric,
        }
    candidates = np.unique(np.concatenate([genuine, impostor]))
    if candidates.size == 1:
        candidates = np.asarray([candidates[0] - 1e-6, candidates[0] + 1e-6])
    best: dict[str, Any] | None = None
    for threshold in candidates:
        metrics = verification_metrics(
            genuine, impostor, threshold=float(threshold), metric=metric
        )
        gap = abs(float(metrics["far"]) - float(metrics["frr"]))
        if best is None or gap < float(best["gap"]):
            best = {
                "threshold": float(threshold),
                "far": float(metrics["far"]),
                "frr": float(metrics["frr"]),
                "gap": gap,
            }
    assert best is not None
    return {
        "available": True,
        "metric": metric,
        "eer": (best["far"] + best["frr"]) / 2.0,
        "threshold": best["threshold"],
        "far_at_eer": best["far"],
        "frr_at_eer": best["frr"],
        "genuine_count": int(genuine.size),
        "impostor_count": int(impostor.size),
    }


def roc_auc_ovr(
    y_true: np.ndarray | list[str],
    probabilities: np.ndarray,
    classes: list[str],
) -> dict[str, Any]:
    """Macro one-vs-rest ROC-AUC when the test split contains enough classes."""

    true_values = np.asarray(y_true, dtype=object)
    present = {str(value) for value in true_values.tolist()}
    missing = [label for label in classes if label not in present]
    if len(present) < 2 or missing:
        return {
            "available": False,
            "reason": (
                "ROC-AUC requires every model class in the test split; missing: "
                + (", ".join(missing) if missing else "all but one class")
            ),
        }
    try:
        auc = float(
            roc_auc_score(
                true_values,
                probabilities,
                labels=classes,
                multi_class="ovr",
                average="macro",
            )
        )
    except (ValueError, TypeError) as error:
        return {"available": False, "reason": str(error)}
    return {"available": True, "roc_auc_ovr_macro": auc, "classes": list(classes)}


def measure_inference_latency(
    model: TrainedModel,
    vectors: np.ndarray,
    *,
    repeats: int = 20,
) -> dict[str, Any]:
    """Measure single-probe and batch prediction latency in milliseconds."""

    if vectors.ndim != 2 or vectors.shape[0] == 0:
        return {"available": False, "reason": "No vectors were supplied."}
    single = vectors[:1]
    started = time.perf_counter()
    for _ in range(max(1, repeats)):
        model.predict(single)
    single_ms = (time.perf_counter() - started) * 1000.0 / max(1, repeats)
    started = time.perf_counter()
    model.predict(vectors)
    batch_ms = (time.perf_counter() - started) * 1000.0
    return {
        "available": True,
        "repeats": max(1, repeats),
        "single_probe_ms": float(single_ms),
        "batch_size": int(vectors.shape[0]),
        "batch_ms": float(batch_ms),
        "per_sample_ms": float(batch_ms / vectors.shape[0]),
    }


@dataclass
class EvaluationReport:
    """All measured evaluation output for one fitted model."""

    algorithm: str
    split: FeatureSplit
    train: dict[str, Any]
    validation: dict[str, Any]
    test: dict[str, Any]
    error_rates: dict[str, Any]
    roc_auc: dict[str, Any]
    latency: dict[str, Any]
    overfitting: dict[str, Any]
    test_labels: list[str] = field(default_factory=list)
    test_predictions: list[str] = field(default_factory=list)
    test_probabilities: list[list[float]] | None = None
    class_labels: list[str] = field(default_factory=list)
    dataset_version: str = ""
    embedding_info: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    plots: dict[str, str] = field(default_factory=dict)
    generated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self, *, include_predictions: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "algorithm": self.algorithm,
            "split": self.split.to_dict(),
            "train": json_safe(self.train),
            "validation": json_safe(self.validation),
            "test": json_safe(self.test),
            "error_rates": json_safe(self.error_rates),
            "roc_auc": json_safe(self.roc_auc),
            "latency": json_safe(self.latency),
            "overfitting": json_safe(self.overfitting),
            "class_labels": list(self.class_labels),
            "dataset_version": self.dataset_version,
            "embedding_info": json_safe(self.embedding_info),
            "notes": list(self.notes),
            "plots": dict(self.plots),
            "generated_at": self.generated_at,
        }
        if include_predictions:
            payload["test_labels"] = list(self.test_labels)
            payload["test_predictions"] = list(self.test_predictions)
            payload["test_probabilities"] = (
                json_safe(self.test_probabilities)
                if self.test_probabilities is not None
                else None
            )
        return payload


def _plot_confusion_matrix(report: EvaluationReport, path: Path) -> None:
    matrix = np.asarray(report.test["confusion_matrix"], dtype=float)
    labels = report.test["labels"]
    figure, axis = plt.subplots(figsize=(max(6, len(labels) * 0.8), max(5, len(labels) * 0.7)))
    sns.heatmap(
        matrix,
        annot=True,
        fmt="g",
        cmap="Greys",
        cbar=False,
        xticklabels=labels,
        yticklabels=labels,
        ax=axis,
    )
    axis.set_xlabel("Predicted subject")
    axis.set_ylabel("True subject")
    axis.set_title("Held-out test confusion matrix")
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def _plot_per_class(report: EvaluationReport, path: Path) -> None:
    rows = [
        {"subject": label, **metrics}
        for label, metrics in report.test["per_class"].items()
    ]
    frame = pd.DataFrame(rows)
    figure, axis = plt.subplots(figsize=(max(6, len(rows) * 0.7), 4))
    frame.set_index("subject")[["precision", "recall", "f1"]].plot(
        kind="bar", ax=axis, color=["#111827", "#6b7280", "#d1d5db"]
    )
    axis.set_ylim(0, 1.05)
    axis.set_ylabel("Score")
    axis.set_title("Per-subject test metrics")
    axis.tick_params(axis="x", rotation=30)
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def _plot_roc(report: EvaluationReport, path: Path) -> None:
    if report.test_probabilities is None:
        return
    probabilities = np.asarray(report.test_probabilities, dtype=float)
    true_values = np.asarray(report.test_labels, dtype=object)
    figure, axis = plt.subplots(figsize=(6, 5))
    plotted = False
    for index, label in enumerate(report.class_labels):
        binary = (true_values == label).astype(int)
        if binary.min() == binary.max():
            continue
        false_positive, true_positive, _ = roc_curve(binary, probabilities[:, index])
        axis.plot(false_positive, true_positive, label=label, linewidth=1.4)
        plotted = True
    if not plotted:
        plt.close(figure)
        return
    axis.plot([0, 1], [0, 1], linestyle="--", color="#9ca3af", linewidth=1)
    axis.set_xlabel("False positive rate")
    axis.set_ylabel("True positive rate")
    axis.set_title("One-vs-rest ROC curves (test sessions)")
    axis.legend(fontsize=7, loc="lower right")
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def evaluate_trained_model(
    model: TrainedModel,
    features: FeatureSet,
    split: FeatureSplit,
    *,
    repeats: int = 20,
    output_dir: str | Path | None = None,
    dataset_version: str = "",
    embedding_info: dict[str, Any] | None = None,
    notes: list[str] | None = None,
) -> EvaluationReport:
    """Evaluate one fitted model on train, validation, and held-out test splits."""

    train_features, validation_features, test_features = split.subset(features)
    train_predictions = model.predict(train_features.vectors)
    validation_predictions = model.predict(validation_features.vectors)
    test_predictions = model.predict(test_features.vectors)
    class_labels = [str(label) for label in model.classes]
    train_metrics = classification_metrics(
        train_features.labels, train_predictions, labels=class_labels
    )
    validation_metrics = classification_metrics(
        validation_features.labels, validation_predictions, labels=class_labels
    )
    test_metrics = classification_metrics(
        test_features.labels, test_predictions, labels=class_labels
    )

    try:
        test_probabilities = model.predict_proba(test_features.vectors)
    except (AttributeError, ValueError):
        test_probabilities = None
    roc = (
        roc_auc_ovr(test_features.labels, test_probabilities, class_labels)
        if test_probabilities is not None
        else {"available": False, "reason": "This estimator does not expose probabilities."}
    )
    report_notes = list(notes or [])
    report_notes.append(
        "Metrics are measured, not estimated; the test sessions were never used for fitting."
    )
    if not roc.get("available"):
        report_notes.append("ROC-AUC is unavailable for this estimator or split.")
    report = EvaluationReport(
        algorithm=model.algorithm,
        split=split,
        train=train_metrics,
        validation=validation_metrics,
        test=test_metrics,
        error_rates={
            "validation": open_set_error_rates(
                validation_features.labels, validation_predictions, labels=class_labels
            ),
            "test": open_set_error_rates(
                test_features.labels, test_predictions, labels=class_labels
            ),
        },
        roc_auc=roc,
        latency=measure_inference_latency(model, test_features.vectors, repeats=repeats),
        overfitting=overfitting_analysis(
            float(train_metrics["accuracy"]), float(validation_metrics["accuracy"])
        ),
        test_labels=[str(value) for value in test_features.labels.tolist()],
        test_predictions=[str(value) for value in test_predictions.tolist()],
        test_probabilities=(
            test_probabilities.astype(float).tolist() if test_probabilities is not None else None
        ),
        class_labels=class_labels,
        dataset_version=dataset_version,
        embedding_info=dict(embedding_info or {}),
        notes=report_notes,
    )
    if output_dir is not None:
        report.plots = write_evaluation_report(report, output_dir)
    return report


def write_evaluation_report(
    report: EvaluationReport,
    output_dir: str | Path,
) -> dict[str, str]:
    """Persist JSON, CSV, and PNG outputs derived from the measured report."""

    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    report_path = destination / "evaluation.json"
    report_path.write_text(
        json.dumps(report.to_dict(), indent=2, allow_nan=False), encoding="utf-8"
    )
    outputs = {"report": str(report_path)}

    per_class_frame = pd.DataFrame(
        [
            {"subject": label, **metrics}
            for label, metrics in report.test["per_class"].items()
        ]
    )
    per_class_path = destination / "per_class_metrics.csv"
    per_class_frame.to_csv(per_class_path, index=False)
    outputs["per_class_metrics"] = str(per_class_path)

    confusion_path = destination / "confusion_matrix.png"
    _plot_confusion_matrix(report, confusion_path)
    outputs["confusion_matrix"] = str(confusion_path)

    per_class_plot = destination / "per_class_metrics.png"
    _plot_per_class(report, per_class_plot)
    outputs["per_class_plot"] = str(per_class_plot)

    roc_path = destination / "roc_curves.png"
    _plot_roc(report, roc_path)
    if roc_path.is_file():
        outputs["roc_curves"] = str(roc_path)
    return outputs

"""Session-aware hyperparameter tuning with Scikit-learn GridSearchCV.

The search only sees the training sessions. Validation sessions select between
candidate configurations, and the held-out test sessions are scored once at the
end. This keeps the reported test metrics honest and prevents capture-session
leakage.

Grid sizes are deliberately small so the module remains usable on a laptop and
inside teaching notebooks. Larger grids can be supplied explicitly.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import GridSearchCV, GroupKFold, StratifiedGroupKFold

from app.ml.dataset import InsufficientDataError, dataset_fingerprint
from app.ml.embeddings import EmbeddingBatch
from app.ml.train import (
    FeatureSet,
    FeatureSplit,
    TrainedModel,
    build_pipeline,
    normalize_algorithm,
    overfitting_analysis,
    split_feature_set,
    train_model,
)
from app.ml.types import SampleRecord
from app.ml.utils import json_safe, utc_now_iso


def parameter_grid(algorithm: str) -> dict[str, list[Any]]:
    """Return a small, explainable grid for one algorithm.

    Pipeline step prefixes (``kneighborsclassifier__``, ``svc__``, ...) are
    required by Scikit-learn because every estimator is preceded by a scaler.
    """

    key = normalize_algorithm(algorithm)
    if key == "knn":
        return {
            "kneighborsclassifier__n_neighbors": [1, 3, 5, 7],
            "kneighborsclassifier__weights": ["uniform", "distance"],
            "kneighborsclassifier__metric": ["euclidean", "cosine"],
        }
    if key == "svm":
        return {
            "svc__C": [0.1, 1.0, 10.0],
            "svc__gamma": ["scale", 0.01],
            "svc__kernel": ["rbf", "linear"],
        }
    if key == "random_forest":
        return {
            "randomforestclassifier__n_estimators": [100, 200],
            "randomforestclassifier__max_depth": [None, 8, 16],
            "randomforestclassifier__min_samples_leaf": [1, 2],
        }
    if key == "logistic_regression":
        return {
            "logisticregression__C": [0.01, 0.1, 1.0, 10.0],
            "logisticregression__solver": ["lbfgs"],
        }
    raise ValueError(f"Unsupported algorithm: {algorithm}")


def search_space_size(grid: dict[str, list[Any]]) -> int:
    """Count the Cartesian product of a parameter grid."""

    size = 1
    for values in grid.values():
        size *= max(1, len(values))
    return size


def _trim_grid(grid: dict[str, list[Any]], max_candidates: int) -> dict[str, list[Any]]:
    """Reduce a grid deterministically so a search stays lightweight."""

    trimmed = {name: list(values) for name, values in grid.items()}
    while search_space_size(trimmed) > max_candidates:
        largest_name = max(trimmed, key=lambda name: len(trimmed[name]))
        if len(trimmed[largest_name]) <= 1:
            break
        trimmed[largest_name] = trimmed[largest_name][:-1]
    return trimmed


def _cv_splitter(features: FeatureSet, cv_folds: int, seed: int) -> tuple[Any, str, int]:
    class_counts = {
        str(label): int(np.sum(features.labels == label))
        for label in sorted({str(value) for value in features.labels.tolist()})
    }
    group_count = len({str(group) for group in features.groups.tolist()})
    minimum_class_count = min(class_counts.values()) if class_counts else 0
    folds = min(cv_folds, group_count, minimum_class_count)
    if folds < 2:
        raise InsufficientDataError(
            "At least two capture-session groups and two samples per subject are "
            "required for GridSearchCV."
        )
    try:
        splitter = StratifiedGroupKFold(n_splits=folds, shuffle=True, random_state=seed)
        # Validate that the splitter can produce folds before the expensive search.
        next(splitter.split(features.vectors, features.labels, groups=features.groups))
        return splitter, "StratifiedGroupKFold", folds
    except ValueError:
        return GroupKFold(n_splits=folds), "GroupKFold", folds


def _split_metrics(
    model: TrainedModel,
    features: FeatureSet,
) -> dict[str, Any]:
    predictions = model.predict(features.vectors)
    return {
        "sample_count": len(features),
        "accuracy": float(accuracy_score(features.labels, predictions)),
        "f1_macro": float(
            f1_score(features.labels, predictions, average="macro", zero_division=0)
        ),
    }


@dataclass
class TuningResult:
    """GridSearchCV output with untouched validation and test scores."""

    algorithm: str
    best_parameters: dict[str, Any]
    best_cv_score: float
    cv_strategy: str
    cv_folds: int
    candidates_evaluated: int
    search_seconds: float
    best_model: TrainedModel
    features: FeatureSet
    split: FeatureSplit
    train_metrics: dict[str, Any]
    validation_metrics: dict[str, Any]
    test_metrics: dict[str, Any]
    overfitting: dict[str, Any]
    dataset_version: str = ""
    embedding_info: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    generated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "best_parameters": json_safe(self.best_parameters),
            "best_cv_score": round(self.best_cv_score, 6),
            "cv_strategy": self.cv_strategy,
            "cv_folds": self.cv_folds,
            "candidates_evaluated": self.candidates_evaluated,
            "search_seconds": round(self.search_seconds, 6),
            "best_model": self.best_model.to_dict(),
            "split": self.split.to_dict(),
            "train_metrics": json_safe(self.train_metrics),
            "validation_metrics": json_safe(self.validation_metrics),
            "test_metrics": json_safe(self.test_metrics),
            "overfitting": json_safe(self.overfitting),
            "dataset_version": self.dataset_version,
            "embedding_info": json_safe(self.embedding_info),
            "notes": list(self.notes),
            "generated_at": self.generated_at,
        }


def _strip_step_prefix(parameters: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for name, value in parameters.items():
        cleaned[name.split("__", 1)[-1]] = value
    return cleaned


def tune_and_evaluate(
    features: FeatureSet | EmbeddingBatch,
    algorithm: str,
    *,
    test_size: float = 0.2,
    validation_size: float = 0.2,
    seed: int = 42,
    cv_folds: int = 3,
    min_samples_per_class: int = 3,
    grid: dict[str, list[Any]] | None = None,
    max_candidates: int = 24,
    data_source: str = "unknown",
) -> TuningResult:
    """Tune one algorithm on training sessions and score validation/test once."""

    key = normalize_algorithm(algorithm)
    feature_set = features if isinstance(features, FeatureSet) else FeatureSet.from_batch(features)
    split = split_feature_set(
        feature_set,
        test_size=test_size,
        validation_size=validation_size,
        seed=seed,
        min_samples_per_class=min_samples_per_class,
    )
    train_features, validation_features, test_features = split.subset(feature_set)
    search_grid = _trim_grid(dict(grid or parameter_grid(key)), max_candidates)
    splitter, strategy, folds = _cv_splitter(train_features, cv_folds, seed)

    pipeline = build_pipeline(key, seed=seed)
    search = GridSearchCV(
        pipeline,
        search_grid,
        cv=splitter,
        scoring="f1_macro",
        refit=True,
        n_jobs=1,
        error_score="raise",
        return_train_score=True,
    )
    started = time.perf_counter()
    try:
        search.fit(train_features.vectors, train_features.labels, groups=train_features.groups)
    except (ValueError, TypeError) as error:
        raise InsufficientDataError(f"GridSearchCV failed: {error}") from error
    search_seconds = time.perf_counter() - started

    best_pipeline = search.best_estimator_
    train_score = float(best_pipeline.score(train_features.vectors, train_features.labels))
    best_model = TrainedModel(
        pipeline=best_pipeline,
        algorithm=key,
        parameters=_strip_step_prefix(dict(search.best_params_)),
        classes=[str(label) for label in best_pipeline.classes_],
        training_seconds=search_seconds,
        train_score=train_score,
        sample_count=len(train_features),
        feature_dimension=int(train_features.vectors.shape[1]),
        seed=seed,
    )
    train_metrics = _split_metrics(best_model, train_features)
    validation_metrics = _split_metrics(best_model, validation_features)
    test_metrics = _split_metrics(best_model, test_features)
    notes = [
        "GridSearchCV used capture-session groups; the test sessions were never searched.",
        "The selection metric is macro F1 so a large subject class cannot dominate.",
        f"{len(search.cv_results_['params'])} parameter combinations were evaluated.",
    ]
    if "synthetic" in data_source.lower():
        notes.append(
            "Synthetic non-biometric data: these scores demonstrate the tuning workflow, "
            "not biometric accuracy."
        )
    return TuningResult(
        algorithm=key,
        best_parameters=_strip_step_prefix(dict(search.best_params_)),
        best_cv_score=float(search.best_score_),
        cv_strategy=strategy,
        cv_folds=folds,
        candidates_evaluated=len(search.cv_results_["params"]),
        search_seconds=search_seconds,
        best_model=best_model,
        features=feature_set,
        split=split,
        train_metrics=train_metrics,
        validation_metrics=validation_metrics,
        test_metrics=test_metrics,
        overfitting=overfitting_analysis(
            float(train_metrics["accuracy"]), float(validation_metrics["accuracy"])
        ),
        notes=notes,
    )


def tune_and_evaluate_records(
    records: list[SampleRecord],
    embeddings: EmbeddingBatch,
    algorithm: str,
    **kwargs: Any,
) -> TuningResult:
    """Tune one algorithm and attach the image-dataset fingerprint."""

    result = tune_and_evaluate(embeddings, algorithm, **kwargs)
    result.dataset_version = dataset_fingerprint(records)
    result.embedding_info = embeddings.info.to_dict()
    return result


def refit_best_on_train_validation(
    features: FeatureSet,
    result: TuningResult,
    *,
    seed: int = 42,
) -> TrainedModel:
    """Refit the selected configuration on train+validation after test scoring."""

    combined = FeatureSet(
        vectors=np.vstack(
            [
                features.vectors[result.split.train_indices],
                features.vectors[result.split.validation_indices],
            ]
        ),
        labels=np.concatenate(
            [
                features.labels[result.split.train_indices],
                features.labels[result.split.validation_indices],
            ]
        ),
        groups=np.concatenate(
            [
                features.groups[result.split.train_indices],
                features.groups[result.split.validation_indices],
            ]
        ),
        sample_ids=[
            features.sample_ids[int(index)]
            for index in np.concatenate(
                [result.split.train_indices, result.split.validation_indices]
            )
        ],
    )
    return train_model(combined, result.algorithm, parameters=result.best_parameters, seed=seed)

"""Reusable Scikit-learn training pipelines for Phase 2.

K-Nearest Neighbours is the primary algorithm because it is easy to explain,
works well with small, well-separated embedding datasets, and makes no strong
assumption about the shape of a subject's embedding cluster. SVM, Random Forest,
and Logistic Regression are included for comparison.

All splitters operate on capture-session groups. The final test split is never
used for hyperparameter selection.
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import (
    GroupKFold,
    GroupShuffleSplit,
    StratifiedGroupKFold,
    cross_validate,
)
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from app.ml.dataset import InsufficientDataError, dataset_fingerprint
from app.ml.embeddings import EmbeddingBatch
from app.ml.types import EmbeddingRecord, SampleRecord
from app.ml.utils import json_safe, utc_now_iso


class Algorithm(str, Enum):
    KNN = "knn"
    SVM = "svm"
    RANDOM_FOREST = "random_forest"
    LOGISTIC_REGRESSION = "logistic_regression"


@dataclass(frozen=True)
class AlgorithmInfo:
    key: str
    name: str
    description: str
    advantages: tuple[str, ...]
    limitations: tuple[str, ...]
    default_parameters: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "description": self.description,
            "advantages": list(self.advantages),
            "limitations": list(self.limitations),
            "default_parameters": dict(self.default_parameters),
        }


ALGORITHM_INFO: dict[str, AlgorithmInfo] = {
    Algorithm.KNN.value: AlgorithmInfo(
        key=Algorithm.KNN.value,
        name="K-Nearest Neighbours",
        description=(
            "Classifies an embedding by the majority label of its closest training "
            "embeddings. It is the primary Phase 2 classifier."
        ),
        advantages=(
            "Simple to explain and inspect",
            "No training phase beyond storing examples",
            "Works well when same-subject embeddings form tight clusters",
            "Easy to add newly consented samples",
        ),
        limitations=(
            "Prediction cost grows with dataset size",
            "Sensitive to feature scaling and irrelevant dimensions",
            "Majority vote can be dominated by a large class",
            "Does not provide a calibrated identity probability",
        ),
        default_parameters={
            "n_neighbors": 5,
            "weights": "distance",
            "metric": "euclidean",
        },
    ),
    Algorithm.SVM.value: AlgorithmInfo(
        key=Algorithm.SVM.value,
        name="Support Vector Machine",
        description=(
            "Finds a maximum-margin decision boundary, with an RBF kernel for "
            "non-linear embedding clusters."
        ),
        advantages=(
            "Effective in high-dimensional spaces",
            "Strong margin-based generalization",
            "Kernel trick handles non-linear class boundaries",
        ),
        limitations=(
            "Less interpretable than KNN",
            "Requires careful scaling and hyperparameter tuning",
            "Probability estimates need an internal calibration step",
            "Can be slow on large datasets",
        ),
        default_parameters={"kernel": "rbf", "C": 1.0, "gamma": "scale"},
    ),
    Algorithm.RANDOM_FOREST.value: AlgorithmInfo(
        key=Algorithm.RANDOM_FOREST.value,
        name="Random Forest",
        description=(
            "An ensemble of decision trees that votes on the subject label. It is "
            "robust to non-linear relationships and noisy dimensions."
        ),
        advantages=(
            "Handles non-linear boundaries and interactions",
            "Robust to outliers and irrelevant features",
            "Provides feature-importance diagnostics",
            "Works without extensive scaling",
        ),
        limitations=(
            "Large ensembles are slower and use more memory",
            "Probability estimates are often overconfident",
            "Less transparent than a single decision tree",
            "Can overfit small datasets without depth limits",
        ),
        default_parameters={
            "n_estimators": 200,
            "max_depth": None,
            "class_weight": "balanced",
        },
    ),
    Algorithm.LOGISTIC_REGRESSION.value: AlgorithmInfo(
        key=Algorithm.LOGISTIC_REGRESSION.value,
        name="Logistic Regression",
        description=(
            "A linear probabilistic baseline. It is useful for checking whether the "
            "embedding classes are approximately linearly separable."
        ),
        advantages=(
            "Fast and computationally efficient",
            "Produces interpretable coefficients",
            "Useful as a simple baseline",
            "Outputs probabilities",
        ),
        limitations=(
            "Assumes a linear decision boundary",
            "May underfit complex face-embedding clusters",
            "Sensitive to feature scaling",
            "Multiclass probabilities require a clear reference class strategy",
        ),
        default_parameters={"C": 1.0, "max_iter": 2000, "class_weight": "balanced"},
    ),
}


def algorithm_catalog() -> list[dict[str, Any]]:
    """Return the algorithm metadata used by the admin dashboard and docs."""

    return [ALGORITHM_INFO[key].to_dict() for key in ALGORITHM_INFO]


def normalize_algorithm(algorithm: str | Algorithm) -> str:
    value = algorithm.value if isinstance(algorithm, Algorithm) else str(algorithm).lower()
    if value not in ALGORITHM_INFO:
        raise ValueError(
            f"Unsupported algorithm: {algorithm}. Choose from {', '.join(ALGORITHM_INFO)}."
        )
    return value


def build_estimator(
    algorithm: str | Algorithm,
    *,
    seed: int = 42,
    **parameters: Any,
) -> Any:
    """Create a Scikit-learn estimator with reproducible defaults."""

    key = normalize_algorithm(algorithm)
    if key == Algorithm.KNN.value:
        options = {
            "n_neighbors": 5,
            "weights": "distance",
            "metric": "euclidean",
            "n_jobs": -1,
            **parameters,
        }
        return KNeighborsClassifier(**options)
    if key == Algorithm.SVM.value:
        options = {
            "kernel": "rbf",
            "C": 1.0,
            "gamma": "scale",
            "probability": True,
            "class_weight": "balanced",
            "random_state": seed,
            **parameters,
        }
        return SVC(**options)
    if key == Algorithm.RANDOM_FOREST.value:
        options = {
            "n_estimators": 200,
            "max_depth": None,
            "class_weight": "balanced",
            "random_state": seed,
            "n_jobs": -1,
            **parameters,
        }
        return RandomForestClassifier(**options)
    if key == Algorithm.LOGISTIC_REGRESSION.value:
        options = {
            "C": 1.0,
            "max_iter": 2000,
            "class_weight": "balanced",
            "random_state": seed,
            **parameters,
        }
        return LogisticRegression(**options)
    raise AssertionError("Algorithm validation should have rejected this value.")


def build_pipeline(
    algorithm: str | Algorithm,
    *,
    seed: int = 42,
    **parameters: Any,
) -> Pipeline:
    """StandardScaler plus estimator, so distance-based models are comparable."""

    key = normalize_algorithm(algorithm)
    step_names = {
        Algorithm.KNN.value: "kneighborsclassifier",
        Algorithm.SVM.value: "svc",
        Algorithm.RANDOM_FOREST.value: "randomforestclassifier",
        Algorithm.LOGISTIC_REGRESSION.value: "logisticregression",
    }
    return Pipeline(
        [
            ("scaler", StandardScaler()),
            (step_names[key], build_estimator(key, seed=seed, **parameters)),
        ]
    )


@dataclass(frozen=True)
class FeatureSet:
    """Embedding matrix plus labels, capture-session groups, and sample IDs."""

    vectors: np.ndarray
    labels: np.ndarray
    groups: np.ndarray
    sample_ids: list[str]

    def __post_init__(self) -> None:
        if self.vectors.ndim != 2:
            raise ValueError("Feature vectors must be a two-dimensional matrix.")
        if len(self.labels) != self.vectors.shape[0]:
            raise ValueError("Labels must match the number of feature rows.")
        if len(self.groups) != self.vectors.shape[0]:
            raise ValueError("Groups must match the number of feature rows.")
        if len(self.sample_ids) != self.vectors.shape[0]:
            raise ValueError("Sample IDs must match the number of feature rows.")

    def __len__(self) -> int:
        return int(self.vectors.shape[0])

    @classmethod
    def from_batch(cls, batch: EmbeddingBatch) -> FeatureSet:
        return cls(
            vectors=np.asarray(batch.vectors, dtype=np.float32),
            labels=np.asarray(batch.labels, dtype=object),
            groups=np.asarray(batch.groups, dtype=object),
            sample_ids=list(batch.sample_ids),
        )

    @classmethod
    def from_records(cls, records: list[EmbeddingRecord]) -> FeatureSet:
        if not records:
            raise InsufficientDataError("No embedding records were supplied.")
        return cls(
            vectors=np.vstack([record.vector for record in records]).astype(np.float32),
            labels=np.asarray([record.subject_id for record in records], dtype=object),
            groups=np.asarray([record.session_id for record in records], dtype=object),
            sample_ids=[record.sample_id for record in records],
        )


@dataclass(frozen=True)
class FeatureSplit:
    """Indices and session metadata for a leakage-safe feature split."""

    train_indices: np.ndarray
    validation_indices: np.ndarray
    test_indices: np.ndarray
    seed: int
    train_sessions: tuple[str, ...]
    validation_sessions: tuple[str, ...]
    test_sessions: tuple[str, ...]

    def subset(self, features: FeatureSet) -> tuple[FeatureSet, FeatureSet, FeatureSet]:
        def take(indices: np.ndarray) -> FeatureSet:
            return FeatureSet(
                vectors=features.vectors[indices],
                labels=features.labels[indices],
                groups=features.groups[indices],
                sample_ids=[features.sample_ids[int(index)] for index in indices],
            )

        return (
            take(self.train_indices),
            take(self.validation_indices),
            take(self.test_indices),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "seed": self.seed,
            "train_samples": int(len(self.train_indices)),
            "validation_samples": int(len(self.validation_indices)),
            "test_samples": int(len(self.test_indices)),
            "train_sessions": list(self.train_sessions),
            "validation_sessions": list(self.validation_sessions),
            "test_sessions": list(self.test_sessions),
        }


@dataclass
class TrainedModel:
    """A fitted pipeline and its training provenance."""

    pipeline: Pipeline
    algorithm: str
    parameters: dict[str, Any]
    classes: list[str]
    training_seconds: float
    train_score: float
    sample_count: int
    feature_dimension: int
    seed: int

    def predict(self, vectors: np.ndarray) -> np.ndarray:
        return np.asarray(self.pipeline.predict(vectors))

    def predict_proba(self, vectors: np.ndarray) -> np.ndarray:
        if not hasattr(self.pipeline, "predict_proba"):
            raise AttributeError("This pipeline does not expose predict_proba.")
        return np.asarray(self.pipeline.predict_proba(vectors))

    def score(self, vectors: np.ndarray, labels: np.ndarray) -> float:
        return float(self.pipeline.score(vectors, labels))

    def to_dict(self) -> dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "parameters": json_safe(self.parameters),
            "classes": list(self.classes),
            "training_seconds": round(self.training_seconds, 6),
            "train_score": round(self.train_score, 6),
            "sample_count": self.sample_count,
            "feature_dimension": self.feature_dimension,
            "seed": self.seed,
        }


@dataclass
class TrainingResult:
    """Training output including the split and all measured scores."""

    model: TrainedModel
    features: FeatureSet
    split: FeatureSplit
    algorithm: str
    metrics: dict[str, Any]
    cross_validation: dict[str, Any]
    overfitting: dict[str, Any]
    dataset_version: str
    embedding_info: dict[str, Any]
    seed: int
    generated_at: str = field(default_factory=utc_now_iso)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "model": self.model.to_dict(),
            "split": self.split.to_dict(),
            "metrics": json_safe(self.metrics),
            "cross_validation": json_safe(self.cross_validation),
            "overfitting": json_safe(self.overfitting),
            "dataset_version": self.dataset_version,
            "embedding_info": json_safe(self.embedding_info),
            "seed": self.seed,
            "generated_at": self.generated_at,
            "notes": list(self.notes),
        }


def split_feature_set(
    features: FeatureSet,
    *,
    test_size: float = 0.2,
    validation_size: float = 0.2,
    seed: int = 42,
    min_samples_per_class: int = 3,
) -> FeatureSplit:
    """Split embeddings by capture session, never by individual row."""

    if len(features) == 0:
        raise InsufficientDataError("No embeddings are available for splitting.")
    if not 0.0 < test_size < 1.0 or not 0.0 < validation_size < 1.0:
        raise InsufficientDataError("test_size and validation_size must be between 0 and 1.")
    if test_size + validation_size >= 1.0:
        raise InsufficientDataError("test_size + validation_size must be less than 1.")

    groups = features.groups
    unique_groups = sorted({str(group) for group in groups.tolist()})
    if len(unique_groups) < 3:
        raise InsufficientDataError(
            "At least three capture sessions are required for train/validation/test splitting."
        )

    indices = np.arange(len(features))
    splitter = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
    try:
        train_validation_indices, test_indices = next(
            splitter.split(indices, groups=groups)
        )
    except ValueError as error:
        raise InsufficientDataError(f"Test split failed: {error}") from error

    relative_validation_size = validation_size / (1.0 - test_size)
    validation_splitter = GroupShuffleSplit(
        n_splits=1,
        test_size=relative_validation_size,
        random_state=seed + 1,
    )
    try:
        train_indices, validation_indices = next(
            validation_splitter.split(
                train_validation_indices,
                groups=groups[train_validation_indices],
            )
        )
    except ValueError as error:
        raise InsufficientDataError(f"Validation split failed: {error}") from error

    train_indices = train_validation_indices[train_indices]
    validation_indices = train_validation_indices[validation_indices]
    if len(train_indices) == 0 or len(validation_indices) == 0 or len(test_indices) == 0:
        raise InsufficientDataError("A split produced an empty partition.")

    all_classes = {str(label) for label in features.labels.tolist()}
    train_classes = {str(features.labels[int(index)]) for index in train_indices}
    missing_classes = sorted(all_classes - train_classes)
    if missing_classes:
        raise InsufficientDataError(
            "These subjects have no training embeddings after session splitting: "
            f"{', '.join(missing_classes)}. Add more sessions per subject."
        )
    train_counts = Counter(str(features.labels[int(index)]) for index in train_indices)
    too_small = sorted(
        subject for subject, count in train_counts.items() if count < min_samples_per_class
    )
    if too_small:
        raise InsufficientDataError(
            "These subjects have too few training embeddings after session splitting: "
            f"{', '.join(too_small)}."
        )

    return FeatureSplit(
        train_indices=train_indices,
        validation_indices=validation_indices,
        test_indices=test_indices,
        seed=seed,
        train_sessions=tuple(sorted({str(features.groups[int(i)]) for i in train_indices})),
        validation_sessions=tuple(
            sorted({str(features.groups[int(i)]) for i in validation_indices})
        ),
        test_sessions=tuple(sorted({str(features.groups[int(i)]) for i in test_indices})),
    )


def cross_validate_model(
    estimator: Any,
    features: FeatureSet,
    *,
    cv_folds: int = 3,
    seed: int = 42,
) -> dict[str, Any]:
    """Cross-validate on training data with session-aware folds."""

    class_counts = Counter(str(label) for label in features.labels.tolist())
    unique_groups = len({str(group) for group in features.groups.tolist()})
    minimum_class_count = min(class_counts.values()) if class_counts else 0
    n_splits = min(cv_folds, unique_groups, minimum_class_count)
    if n_splits < 2:
        return {
            "available": False,
            "reason": "Not enough groups or per-class samples for cross-validation.",
            "folds": 0,
        }

    strategies: list[tuple[str, Any]] = [
        (
            "StratifiedGroupKFold",
            StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed),
        ),
        ("GroupKFold", GroupKFold(n_splits=n_splits)),
    ]
    last_error: Exception | None = None
    for strategy_name, cv in strategies:
        try:
            scores = cross_validate(
                estimator,
                features.vectors,
                features.labels,
                groups=features.groups,
                cv=cv,
                scoring={"accuracy": "accuracy", "f1_macro": "f1_macro"},
                n_jobs=1,
                error_score="raise",
            )
        except (ValueError, TypeError) as error:
            last_error = error
            continue
        return {
            "available": True,
            "strategy": strategy_name,
            "folds": n_splits,
            "accuracy_mean": float(np.mean(scores["test_accuracy"])),
            "accuracy_std": float(np.std(scores["test_accuracy"])),
            "f1_macro_mean": float(np.mean(scores["test_f1_macro"])),
            "f1_macro_std": float(np.std(scores["test_f1_macro"])),
        }
    return {
        "available": False,
        "reason": f"Cross-validation failed: {last_error}",
        "folds": 0,
    }


def overfitting_analysis(train_score: float, validation_score: float) -> dict[str, Any]:
    """Describe the train/validation gap without hiding small datasets."""

    gap = train_score - validation_score
    if train_score < 0.6 and validation_score < 0.6:
        status = "possible_underfitting"
        note = "Both training and validation scores are low; the model may be too simple."
    elif gap > 0.2 and train_score > 0.8:
        status = "possible_overfitting"
        note = "Training performance is much higher than validation performance."
    elif gap > 0.1:
        status = "high_generalization_gap"
        note = "The train/validation gap is noticeable; collect more sessions if possible."
    else:
        status = "reasonable_fit"
        note = "Training and validation scores are reasonably close."
    return {
        "status": status,
        "train_score": float(train_score),
        "validation_score": float(validation_score),
        "gap": float(gap),
        "note": note,
    }


def train_model(
    features: FeatureSet,
    algorithm: str | Algorithm,
    *,
    parameters: dict[str, Any] | None = None,
    seed: int = 42,
) -> TrainedModel:
    """Fit one pipeline and measure actual training time."""

    key = normalize_algorithm(algorithm)
    options = dict(parameters or {})
    pipeline = build_pipeline(key, seed=seed, **options)
    started = time.perf_counter()
    pipeline.fit(features.vectors, features.labels)
    training_seconds = time.perf_counter() - started
    train_score = float(pipeline.score(features.vectors, features.labels))
    return TrainedModel(
        pipeline=pipeline,
        algorithm=key,
        parameters=options,
        classes=[str(label) for label in pipeline.classes_],
        training_seconds=training_seconds,
        train_score=train_score,
        sample_count=len(features),
        feature_dimension=int(features.vectors.shape[1]),
        seed=seed,
    )


def _score_split(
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


def train_and_evaluate(
    features: FeatureSet | EmbeddingBatch,
    algorithm: str | Algorithm,
    *,
    test_size: float = 0.2,
    validation_size: float = 0.2,
    seed: int = 42,
    cv_folds: int = 3,
    parameters: dict[str, Any] | None = None,
    min_samples_per_class: int = 3,
    data_source: str = "unknown",
) -> TrainingResult:
    """Train on the training sessions and measure validation/test performance.

    The test partition is created before training and is never used for
    hyperparameter selection or model fitting.
    """

    feature_set = features if isinstance(features, FeatureSet) else FeatureSet.from_batch(features)
    split = split_feature_set(
        feature_set,
        test_size=test_size,
        validation_size=validation_size,
        seed=seed,
        min_samples_per_class=min_samples_per_class,
    )
    train_features, validation_features, test_features = split.subset(feature_set)
    model = train_model(train_features, algorithm, parameters=parameters, seed=seed)

    metrics = {
        "train": _score_split(model, train_features),
        "validation": _score_split(model, validation_features),
        "test": _score_split(model, test_features),
    }
    metrics["train_validation_gap"] = (
        metrics["train"]["accuracy"] - metrics["validation"]["accuracy"]
    )
    cv_result = cross_validate_model(
        build_pipeline(algorithm, seed=seed, **(parameters or {})),
        train_features,
        cv_folds=cv_folds,
        seed=seed,
    )
    overfitting = overfitting_analysis(
        metrics["train"]["accuracy"], metrics["validation"]["accuracy"]
    )
    notes: list[str] = [
        "Metrics are measured on a session-separated held-out test split.",
        "Classifier probabilities are not guaranteed identity confidence.",
    ]
    if "synthetic" in data_source.lower():
        notes.append(
            "This run uses synthetic non-biometric data. Results demonstrate the "
            "pipeline only and are not biometric accuracy."
        )
    return TrainingResult(
        model=model,
        features=feature_set,
        split=split,
        algorithm=normalize_algorithm(algorithm),
        metrics=metrics,
        cross_validation=cv_result,
        overfitting=overfitting,
        dataset_version=dataset_fingerprint([]),
        embedding_info={},
        seed=seed,
        notes=notes,
    )


def train_and_evaluate_records(
    records: list[SampleRecord],
    embeddings: EmbeddingBatch,
    algorithm: str | Algorithm,
    **kwargs: Any,
) -> TrainingResult:
    """Convenience wrapper that records the image-dataset fingerprint."""

    result = train_and_evaluate(embeddings, algorithm, **kwargs)
    result.dataset_version = dataset_fingerprint(records)
    result.embedding_info = embeddings.info.to_dict()
    if embeddings.info.backend == "synthetic" and not any(
        "synthetic" in note.lower() for note in result.notes
    ):
        result.notes.append(
            "Embeddings come from the synthetic descriptor, not a facial recognition model."
        )
    return result


def compare_algorithms(
    features: FeatureSet | EmbeddingBatch,
    algorithms: list[str | Algorithm] | None = None,
    **kwargs: Any,
) -> list[dict[str, Any]]:
    """Train each algorithm on the same split and report actual comparison rows."""

    selected = algorithms or [Algorithm.KNN, Algorithm.SVM, Algorithm.RANDOM_FOREST]
    rows: list[dict[str, Any]] = []
    for algorithm in selected:
        key = normalize_algorithm(algorithm)
        try:
            result = train_and_evaluate(features, key, **kwargs)
        except (InsufficientDataError, ValueError) as error:
            rows.append({"algorithm": key, "status": "error", "error": str(error)})
            continue
        rows.append(
            {
                "algorithm": key,
                "status": "trained",
                "validation_accuracy": result.metrics["validation"]["accuracy"],
                "validation_f1_macro": result.metrics["validation"]["f1_macro"],
                "test_accuracy": result.metrics["test"]["accuracy"],
                "test_f1_macro": result.metrics["test"]["f1_macro"],
                "training_seconds": result.model.training_seconds,
                "cross_validation": result.cross_validation,
                "overfitting": result.overfitting,
            }
        )
    return rows


def train_final_model(
    features: FeatureSet,
    split: FeatureSplit,
    algorithm: str | Algorithm,
    *,
    parameters: dict[str, Any] | None = None,
    seed: int = 42,
) -> TrainedModel:
    """Refit on train+validation for deployment after the test set is evaluated."""

    combined = FeatureSet(
        vectors=np.vstack(
            [features.vectors[split.train_indices], features.vectors[split.validation_indices]]
        ),
        labels=np.concatenate(
            [features.labels[split.train_indices], features.labels[split.validation_indices]]
        ),
        groups=np.concatenate(
            [features.groups[split.train_indices], features.groups[split.validation_indices]]
        ),
        sample_ids=[
            features.sample_ids[int(index)]
            for index in np.concatenate([split.train_indices, split.validation_indices])
        ],
    )
    return train_model(combined, algorithm, parameters=parameters, seed=seed)

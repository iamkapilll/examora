"""Exploratory data analysis for datasets and embeddings.

The analysis functions only report values computed from the supplied samples.
They never invent class counts, image quality values, or accuracy figures.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from app.ml.preprocessing import ImageReadError, image_statistics, read_image
from app.ml.types import SampleRecord


def records_to_frame(records: list[SampleRecord]) -> pd.DataFrame:
    """Convert sample records into a Pandas frame for analysis."""

    return pd.DataFrame(
        [
            {
                "sample_id": record.sample_id,
                "subject_id": record.subject_id,
                "session_id": record.session_id,
                "image_path": record.relative_path or str(record.image_path),
                "consent_granted": record.consent_granted,
                "captured_at": record.captured_at,
                "source": record.source,
            }
            for record in records
        ]
    )


def dataset_summary(records: list[SampleRecord]) -> dict[str, Any]:
    """Return counts and class/session distributions computed from real records."""

    if not records:
        return {
            "sample_count": 0,
            "subject_count": 0,
            "session_count": 0,
            "class_counts": {},
            "session_counts": {},
            "source_counts": {},
            "consented_count": 0,
        }
    subject_counts = Counter(record.subject_id for record in records)
    session_counts = Counter(record.session_id for record in records)
    return {
        "sample_count": len(records),
        "subject_count": len(subject_counts),
        "session_count": len(session_counts),
        "class_counts": dict(sorted(subject_counts.items())),
        "session_counts": dict(sorted(session_counts.items())),
        "source_counts": dict(sorted(Counter(record.source for record in records).items())),
        "consented_count": sum(1 for record in records if record.consent_granted),
        "samples_per_subject_min": min(subject_counts.values()),
        "samples_per_subject_max": max(subject_counts.values()),
    }


def image_statistics_frame(
    records: list[SampleRecord],
    *,
    limit: int | None = None,
) -> pd.DataFrame:
    """Read images and return quality statistics for the available samples."""

    rows: list[dict[str, Any]] = []
    for record in records[:limit] if limit is not None else records:
        try:
            image = read_image(record.image_path)
        except (ImageReadError, OSError):
            rows.append(
                {
                    "sample_id": record.sample_id,
                    "subject_id": record.subject_id,
                    "session_id": record.session_id,
                    "error": "image could not be decoded",
                }
            )
            continue
        stats = image_statistics(image)
        rows.append(
            {
                "sample_id": record.sample_id,
                "subject_id": record.subject_id,
                "session_id": record.session_id,
                **stats,
            }
        )
    return pd.DataFrame(rows)


def embedding_summary(
    vectors: np.ndarray,
    labels: np.ndarray,
    groups: np.ndarray | None = None,
) -> dict[str, Any]:
    """Summarize embedding dimensionality, class counts, and class separation."""

    if vectors.ndim != 2 or vectors.shape[0] == 0:
        return {"sample_count": 0, "dimension": 0}
    class_counts = Counter(str(label) for label in labels.tolist())
    summary: dict[str, Any] = {
        "sample_count": int(vectors.shape[0]),
        "dimension": int(vectors.shape[1]),
        "class_counts": dict(sorted(class_counts.items())),
        "vector_mean": float(np.mean(vectors)),
        "vector_std": float(np.std(vectors)),
    }
    if groups is not None:
        summary["session_count"] = len({str(group) for group in groups.tolist()})
    centers = []
    for subject in sorted(class_counts):
        mask = np.asarray([str(label) == subject for label in labels.tolist()])
        centers.append(vectors[mask].mean(axis=0))
    if len(centers) > 1:
        center_matrix = np.vstack(centers)
        pairwise = np.linalg.norm(center_matrix[:, None, :] - center_matrix[None, :, :], axis=2)
        upper = pairwise[np.triu_indices_from(pairwise, k=1)]
        summary["between_class_mean_distance"] = float(np.mean(upper))
        summary["between_class_min_distance"] = float(np.min(upper))
    return summary


def _save_bar_chart(series: pd.Series, title: str, xlabel: str, path: Path) -> None:
    figure, axis = plt.subplots(figsize=(max(6, len(series) * 0.7), 4))
    sns.barplot(x=series.index.astype(str), y=series.values, ax=axis, color="#6b7280")
    axis.set_title(title)
    axis.set_xlabel(xlabel)
    axis.set_ylabel("Samples")
    axis.tick_params(axis="x", rotation=30)
    figure.tight_layout()
    figure.savefig(path, dpi=140)
    plt.close(figure)


def write_eda_report(
    records: list[SampleRecord],
    output_dir: str | Path,
    *,
    include_images: bool = True,
    image_limit: int = 200,
) -> dict[str, str]:
    """Write JSON/CSV summaries and Matplotlib/Seaborn plots to disk."""

    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    summary = dataset_summary(records)
    summary_path = destination / "dataset_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    outputs = {"summary": str(summary_path)}
    frame = records_to_frame(records)
    if frame.empty:
        return outputs

    frame.to_csv(destination / "samples.csv", index=False)
    outputs["samples_csv"] = str(destination / "samples.csv")

    class_counts = frame["subject_id"].value_counts().sort_index()
    class_counts.to_csv(destination / "class_counts.csv")
    _save_bar_chart(
        class_counts,
        "Samples per subject",
        "Subject",
        destination / "class_distribution.png",
    )
    outputs["class_distribution"] = str(destination / "class_distribution.png")

    sessions_per_subject = frame.groupby("subject_id")["session_id"].nunique().sort_index()
    sessions_per_subject.to_csv(destination / "sessions_per_subject.csv")
    _save_bar_chart(
        sessions_per_subject,
        "Capture sessions per subject",
        "Subject",
        destination / "sessions_per_subject.png",
    )
    outputs["sessions_per_subject"] = str(destination / "sessions_per_subject.png")

    if include_images and records:
        image_frame = image_statistics_frame(records, limit=image_limit)
        image_frame.to_csv(destination / "image_statistics.csv", index=False)
        outputs["image_statistics"] = str(destination / "image_statistics.csv")
        numeric = image_frame.dropna(subset=["blur_score"]) if "blur_score" in image_frame else None
        if numeric is not None and not numeric.empty:
            figure, axes = plt.subplots(1, 2, figsize=(11, 4))
            sns.histplot(numeric["blur_score"], bins=20, ax=axes[0], color="#6b7280")
            axes[0].set_title("Blur score (Laplacian variance)")
            sns.histplot(numeric["brightness"], bins=20, ax=axes[1], color="#9ca3af")
            axes[1].set_title("Brightness")
            figure.tight_layout()
            figure.savefig(destination / "image_quality.png", dpi=140)
            plt.close(figure)
            outputs["image_quality"] = str(destination / "image_quality.png")
    return outputs


def write_embedding_projection(
    vectors: np.ndarray,
    labels: np.ndarray,
    output_path: str | Path,
) -> str:
    """Project embeddings to two dimensions with PCA for visual inspection."""

    from sklearn.decomposition import PCA

    if vectors.ndim != 2 or vectors.shape[0] < 2:
        raise ValueError("At least two embedding vectors are required for a projection.")
    components = min(2, vectors.shape[1], vectors.shape[0])
    projected = PCA(n_components=components, random_state=42).fit_transform(vectors)
    if projected.shape[1] == 1:
        projected = np.column_stack([projected[:, 0], np.zeros(projected.shape[0])])
    frame = pd.DataFrame(
        {
            "component_1": projected[:, 0],
            "component_2": projected[:, 1],
            "subject": [str(label) for label in labels.tolist()],
        }
    )
    figure, axis = plt.subplots(figsize=(7, 5))
    sns.scatterplot(
        data=frame,
        x="component_1",
        y="component_2",
        hue="subject",
        palette="deep",
        s=45,
        ax=axis,
    )
    axis.set_title("PCA projection of embedding vectors")
    axis.legend(bbox_to_anchor=(1.02, 1), loc="upper left", fontsize=8)
    figure.tight_layout()
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=140)
    plt.close(figure)
    return str(path)

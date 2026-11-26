"""Claimed-identity verification, open-set identification, and calibration.

Two related but different questions are answered here:

* **Identification** - "Who is this?" A probe is compared with every enrolled
  template. The result may be an enrolled subject or ``unknown_identity``.
* **Verification** - "Is this the person who claims this identity?" A probe is
  compared with the claimed template and with the closest alternative. The result
  may be ``verified``, ``rejected``, ``inconclusive``, or ``unknown_identity``.

A verification score is a similarity for cosine (higher is better) or a distance
for Euclidean (lower is better). Thresholds are starting points from the SFace
demo; calibrate them on consented validation data before operational use.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.ml.config import MLSettings, get_ml_settings
from app.ml.embeddings import l2_normalize
from app.ml.evaluate import compute_eer, verification_metrics
from app.ml.types import (
    EmbeddingRecord,
    IdentificationResult,
    VerificationResult,
)

VALID_STATUSES = ("verified", "rejected", "inconclusive", "unknown_identity")


@dataclass(frozen=True)
class EnrollmentTemplate:
    """One subject's enrolled embeddings and their centroid."""

    subject_id: str
    vectors: np.ndarray
    sample_count: int

    def __post_init__(self) -> None:
        if self.vectors.ndim != 2 or self.vectors.shape[0] == 0:
            raise ValueError("Enrollment vectors must be a non-empty matrix.")
        if self.vectors.shape[0] != self.sample_count:
            raise ValueError("sample_count must match the number of vectors.")

    @property
    def dimension(self) -> int:
        return int(self.vectors.shape[1])

    @property
    def centroid(self) -> np.ndarray:
        return l2_normalize(self.vectors.mean(axis=0))

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject_id": self.subject_id,
            "sample_count": self.sample_count,
            "dimension": self.dimension,
        }


def build_enrollment_templates(
    records: Iterable[EmbeddingRecord],
) -> dict[str, EnrollmentTemplate]:
    """Group embedding records by subject and keep every enrolled vector."""

    grouped: dict[str, list[np.ndarray]] = {}
    dimensions: set[int] = set()
    for record in records:
        grouped.setdefault(record.subject_id, []).append(
            np.asarray(record.vector, dtype=np.float32).reshape(-1)
        )
        dimensions.add(int(record.vector.shape[0]))
    if not grouped:
        raise ValueError("At least one embedding record is required for enrollment.")
    if len(dimensions) > 1:
        raise ValueError("All enrollment vectors must have the same dimension.")
    templates: dict[str, EnrollmentTemplate] = {}
    for subject_id, vectors in grouped.items():
        matrix = np.vstack(vectors).astype(np.float32)
        if not np.all(np.isfinite(matrix)):
            raise ValueError(f"Subject {subject_id} contains non-finite embeddings.")
        templates[subject_id] = EnrollmentTemplate(
            subject_id=subject_id,
            vectors=matrix,
            sample_count=matrix.shape[0],
        )
    return templates


def templates_from_batch(
    vectors: np.ndarray,
    labels: np.ndarray,
    sample_ids: list[str] | None = None,
    *,
    model_name: str = "unknown",
    model_version: str = "unknown",
) -> dict[str, EnrollmentTemplate]:
    """Build templates directly from an embedding matrix and labels."""

    matrix = np.asarray(vectors, dtype=np.float32)
    label_values = np.asarray(labels, dtype=object)
    if matrix.ndim != 2 or matrix.shape[0] != len(label_values):
        raise ValueError("Embedding matrix and labels must describe the same samples.")
    identifiers = sample_ids or [f"sample-{index}" for index in range(matrix.shape[0])]
    records = [
        EmbeddingRecord(
            sample_id=identifiers[index],
            subject_id=str(label_values[index]),
            session_id="enrollment",
            vector=matrix[index],
            model_name=model_name,
            model_version=model_version,
            dimension=int(matrix.shape[1]),
        )
        for index in range(matrix.shape[0])
    ]
    return build_enrollment_templates(records)


def _score(probe: np.ndarray, template: EnrollmentTemplate, metric: str) -> float:
    if metric == "cosine":
        normalized = l2_normalize(probe)
        matrix = np.vstack([l2_normalize(row) for row in template.vectors])
        return float(np.max(matrix @ normalized))
    if metric in {"euclidean", "l2"}:
        distances = np.linalg.norm(template.vectors - probe.reshape(1, -1), axis=1)
        return float(np.min(distances))
    raise ValueError(f"Unsupported metric: {metric}. Use cosine or euclidean.")


def _accepts(score: float, threshold: float, metric: str) -> bool:
    if metric == "cosine":
        return score >= threshold
    return score <= threshold


def _margin(claimed: float, other: float | None, metric: str) -> float | None:
    if other is None:
        return None
    if metric == "cosine":
        return claimed - other
    return other - claimed


def _best_subject(scores: dict[str, float], metric: str) -> str | None:
    if not scores:
        return None
    if metric == "cosine":
        return max(scores, key=lambda subject: scores[subject])
    return min(scores, key=lambda subject: scores[subject])


def _second_best(
    scores: dict[str, float], best: str | None, metric: str
) -> tuple[str | None, float | None]:
    remaining = {subject: score for subject, score in scores.items() if subject != best}
    if not remaining:
        return None, None
    subject = _best_subject(remaining, metric)
    return subject, remaining[subject] if subject is not None else None


def verify_claimed_identity(
    probe: np.ndarray,
    claimed_subject: str,
    templates: dict[str, EnrollmentTemplate],
    *,
    metric: str = "cosine",
    threshold: float | None = None,
    min_margin: float | None = None,
    inconclusive_band: float | None = None,
    settings: MLSettings | None = None,
) -> VerificationResult:
    """Decide whether a probe supports a claimed identity.

    The decision is deliberately conservative: a borderline score or a close
    alternative identity produces ``inconclusive`` rather than ``verified``.
    """

    if metric not in {"cosine", "euclidean"}:
        raise ValueError("metric must be cosine or euclidean.")
    resolved = settings or get_ml_settings()
    if threshold is None:
        threshold = (
            resolved.verification_threshold
            if metric == "cosine"
            else resolved.verification_distance_threshold
        )
    if min_margin is None:
        min_margin = resolved.verification_margin
    if inconclusive_band is None:
        inconclusive_band = resolved.inconclusive_band

    probe_vector = np.asarray(probe, dtype=np.float32).reshape(-1)
    if not np.all(np.isfinite(probe_vector)):
        raise ValueError("Probe embedding contains non-finite values.")
    if not templates:
        return VerificationResult(
            status="unknown_identity",
            claimed_subject=claimed_subject,
            best_match_subject=None,
            claimed_score=None,
            best_other_score=None,
            margin=None,
            threshold=float(threshold),
            metric=metric,
            scores={},
            reasons=("No enrollment templates are available.",),
            inconclusive_band=float(inconclusive_band),
            min_margin=float(min_margin),
        )
    dimensions = {template.dimension for template in templates.values()}
    if dimensions != {probe_vector.shape[0]}:
        raise ValueError(
            "Probe dimension does not match the enrollment template dimension."
        )

    scores = {
        subject: _score(probe_vector, template, metric)
        for subject, template in templates.items()
    }
    best_subject = _best_subject(scores, metric)
    claimed_score = scores.get(claimed_subject)
    best_other_score = (
        max(
            (score for subject, score in scores.items() if subject != claimed_subject),
            default=None,
        )
        if metric == "cosine"
        else min(
            (score for subject, score in scores.items() if subject != claimed_subject),
            default=None,
        )
    )
    margin = _margin(claimed_score, best_other_score, metric) if claimed_score is not None else None

    if claimed_score is None:
        return VerificationResult(
            status="unknown_identity",
            claimed_subject=claimed_subject,
            best_match_subject=best_subject,
            claimed_score=None,
            best_other_score=best_other_score,
            margin=None,
            threshold=float(threshold),
            metric=metric,
            scores=scores,
            reasons=(
                "No enrollment template exists for the claimed subject; enrollment is required.",
            ),
            inconclusive_band=float(inconclusive_band),
            min_margin=float(min_margin),
        )

    reasons: list[str] = []
    claimed_passes = _accepts(claimed_score, threshold, metric)
    borderline = abs(claimed_score - threshold) <= inconclusive_band

    if not claimed_passes:
        if (
            best_subject is not None
            and best_subject != claimed_subject
            and _accepts(scores[best_subject], threshold, metric)
        ):
            status = "rejected"
            reasons.append(
                "The probe matches a different enrolled subject more strongly than the claim."
            )
        else:
            status = "unknown_identity"
            reasons.append(
                "The claimed identity did not pass the threshold and no enrolled identity did."
            )
    elif borderline:
        status = "inconclusive"
        reasons.append("The claimed score lies inside the configured inconclusive band.")
    elif (
        best_other_score is not None
        and _accepts(best_other_score, threshold, metric)
        and margin is not None
        and margin < min_margin
    ):
        status = "inconclusive"
        reasons.append(
            "The claimed identity and an alternative identity are too close to distinguish."
        )
    else:
        status = "verified"
        reasons.append("The claimed identity passed the threshold with a sufficient margin.")

    return VerificationResult(
        status=status,
        claimed_subject=claimed_subject,
        best_match_subject=best_subject,
        claimed_score=float(claimed_score),
        best_other_score=float(best_other_score) if best_other_score is not None else None,
        margin=float(margin) if margin is not None else None,
        threshold=float(threshold),
        metric=metric,
        scores={subject: float(score) for subject, score in scores.items()},
        reasons=tuple(reasons),
        inconclusive_band=float(inconclusive_band),
        min_margin=float(min_margin),
    )


def identify_probe(
    probe: np.ndarray,
    templates: dict[str, EnrollmentTemplate],
    *,
    metric: str = "cosine",
    threshold: float | None = None,
    min_margin: float | None = None,
    settings: MLSettings | None = None,
) -> IdentificationResult:
    """Answer "who is this?" and reject probes that match no enrolled subject."""

    if metric not in {"cosine", "euclidean"}:
        raise ValueError("metric must be cosine or euclidean.")
    resolved = settings or get_ml_settings()
    if threshold is None:
        threshold = (
            resolved.verification_threshold
            if metric == "cosine"
            else resolved.verification_distance_threshold
        )
    if min_margin is None:
        min_margin = resolved.verification_margin
    probe_vector = np.asarray(probe, dtype=np.float32).reshape(-1)
    if not np.all(np.isfinite(probe_vector)):
        raise ValueError("Probe embedding contains non-finite values.")
    if not templates:
        return IdentificationResult(
            status="unknown_identity",
            best_match_subject=None,
            best_score=None,
            margin=None,
            threshold=float(threshold),
            metric=metric,
            scores={},
            reasons=("No enrollment templates are available.",),
        )
    dimensions = {template.dimension for template in templates.values()}
    if dimensions != {probe_vector.shape[0]}:
        raise ValueError(
            "Probe dimension does not match the enrollment template dimension."
        )
    scores = {
        subject: _score(probe_vector, template, metric)
        for subject, template in templates.items()
    }
    best_subject = _best_subject(scores, metric)
    assert best_subject is not None
    best_score = scores[best_subject]
    second_subject, second_score = _second_best(scores, best_subject, metric)
    margin = _margin(best_score, second_score, metric) if second_score is not None else None

    if not _accepts(best_score, threshold, metric):
        return IdentificationResult(
            status="unknown_identity",
            best_match_subject=best_subject,
            best_score=float(best_score),
            margin=float(margin) if margin is not None else None,
            threshold=float(threshold),
            metric=metric,
            scores=scores,
            reasons=("No enrolled subject passed the threshold.",),
        )
    if (
        second_score is not None
        and _accepts(second_score, threshold, metric)
        and margin is not None
        and margin < min_margin
    ):
        return IdentificationResult(
            status="inconclusive",
            best_match_subject=best_subject,
            best_score=float(best_score),
            margin=float(margin),
            threshold=float(threshold),
            metric=metric,
            scores=scores,
            reasons=("The top two enrolled subjects are too close to distinguish.",),
        )
    return IdentificationResult(
        status="identified",
        best_match_subject=best_subject,
        best_score=float(best_score),
        margin=float(margin) if margin is not None else None,
        threshold=float(threshold),
        metric=metric,
        scores=scores,
        reasons=("The best enrolled subject passed the threshold.",),
    )


def verification_score_pairs(
    templates: dict[str, EnrollmentTemplate],
    probes: Iterable[tuple[str, np.ndarray]],
    *,
    metric: str = "cosine",
) -> dict[str, list[float]]:
    """Collect genuine and impostor scores for threshold calibration.

    ``probes`` contains ``(true_subject, embedding)`` pairs. A probe is compared
    with its own template (genuine) and every other template (impostor).
    """

    genuine: list[float] = []
    impostor: list[float] = []
    for subject_id, vector in probes:
        if subject_id not in templates:
            continue
        probe = np.asarray(vector, dtype=np.float32).reshape(-1)
        for candidate_id, template in templates.items():
            score = _score(probe, template, metric)
            if candidate_id == subject_id:
                genuine.append(score)
            else:
                impostor.append(score)
    return {"genuine": genuine, "impostor": impostor}


def calibrate_threshold(
    genuine_scores: list[float] | np.ndarray,
    impostor_scores: list[float] | np.ndarray,
    *,
    metric: str = "cosine",
) -> dict[str, Any]:
    """Return the equal-error threshold and the metrics at that point."""

    return compute_eer(genuine_scores, impostor_scores, metric=metric)


def evaluate_verification(
    templates: dict[str, EnrollmentTemplate],
    probes: Iterable[tuple[str, np.ndarray]],
    *,
    metric: str = "cosine",
    threshold: float | None = None,
    settings: MLSettings | None = None,
) -> dict[str, Any]:
    """Measure FAR/FRR/EER on genuine and impostor probe pairs."""

    resolved = settings or get_ml_settings()
    if threshold is None:
        threshold = (
            resolved.verification_threshold
            if metric == "cosine"
            else resolved.verification_distance_threshold
        )
    pairs = verification_score_pairs(templates, probes, metric=metric)
    metrics = verification_metrics(
        pairs["genuine"], pairs["impostor"], threshold=threshold, metric=metric
    )
    eer = compute_eer(pairs["genuine"], pairs["impostor"], metric=metric)
    return {
        "metric": metric,
        "threshold": float(threshold),
        "genuine_count": len(pairs["genuine"]),
        "impostor_count": len(pairs["impostor"]),
        "at_threshold": metrics,
        "eer": eer,
        "note": (
            "Synthetic descriptors do not carry identity information; these rates "
            "demonstrate calibration mechanics only."
        ),
    }

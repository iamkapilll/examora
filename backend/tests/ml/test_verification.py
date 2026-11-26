"""Claimed-identity verification, unknown rejection, and calibration tests."""

from __future__ import annotations

import numpy as np
import pytest

from app.ml.verification import (
    build_enrollment_templates,
    calibrate_threshold,
    evaluate_verification,
    identify_probe,
    templates_from_batch,
    verification_score_pairs,
    verify_claimed_identity,
)


def _templates(known_vectors):
    vectors = np.vstack([known_vectors["subject-a"], known_vectors["subject-b"]])
    labels = np.asarray(
        ["subject-a"] * len(known_vectors["subject-a"])
        + ["subject-b"] * len(known_vectors["subject-b"]),
        dtype=object,
    )
    return templates_from_batch(vectors, labels)


def test_genuine_claim_is_verified(known_vectors):
    templates = _templates(known_vectors)
    probe = known_vectors["subject-a"].mean(axis=0)
    result = verify_claimed_identity(probe, "subject-a", templates, metric="cosine")
    assert result.status == "verified"
    assert result.claimed_score is not None
    assert result.claimed_score > result.threshold
    assert result.best_match_subject == "subject-a"


def test_impostor_claim_is_rejected_or_unknown(known_vectors):
    templates = _templates(known_vectors)
    probe = known_vectors["subject-b"].mean(axis=0)
    result = verify_claimed_identity(probe, "subject-a", templates, metric="cosine")
    assert result.status in {"rejected", "unknown_identity"}
    assert result.best_match_subject == "subject-b"


def test_unenrolled_claim_is_unknown(known_vectors):
    templates = _templates(known_vectors)
    probe = known_vectors["subject-a"].mean(axis=0)
    result = verify_claimed_identity(probe, "subject-c", templates, metric="cosine")
    assert result.status == "unknown_identity"
    assert result.claimed_score is None
    assert result.best_match_subject == "subject-a"


def test_borderline_score_is_inconclusive(known_vectors):
    templates = _templates(known_vectors)
    probe = (known_vectors["subject-a"].mean(axis=0) + known_vectors["subject-b"].mean(axis=0))
    probe = probe / np.linalg.norm(probe)
    result = verify_claimed_identity(
        probe,
        "subject-a",
        templates,
        metric="cosine",
        threshold=0.70,
        inconclusive_band=0.05,
    )
    assert result.status == "inconclusive"
    assert "inconclusive band" in " ".join(result.reasons)


def test_close_alternative_is_inconclusive(known_vectors):
    templates = _templates(known_vectors)
    probe = (known_vectors["subject-a"].mean(axis=0) + known_vectors["subject-b"].mean(axis=0))
    probe = probe / np.linalg.norm(probe)
    result = verify_claimed_identity(
        probe,
        "subject-a",
        templates,
        metric="cosine",
        threshold=0.5,
        min_margin=0.2,
        inconclusive_band=0.01,
    )
    assert result.status == "inconclusive"


def test_identification_returns_known_or_unknown(known_vectors):
    templates = _templates(known_vectors)
    known = identify_probe(
        known_vectors["subject-a"].mean(axis=0), templates, metric="cosine", threshold=0.5
    )
    assert known.status == "identified"
    assert known.best_match_subject == "subject-a"

    rng = np.random.default_rng(2)
    unknown_probe = rng.normal(0.0, 0.01, 8)
    unknown = identify_probe(unknown_probe, templates, metric="cosine", threshold=0.99)
    assert unknown.status == "unknown_identity"


def test_euclidean_metric_uses_lower_is_better(known_vectors):
    templates = _templates(known_vectors)
    probe = known_vectors["subject-a"].mean(axis=0)
    result = verify_claimed_identity(
        probe,
        "subject-a",
        templates,
        metric="euclidean",
        threshold=0.5,
    )
    assert result.status == "verified"
    assert result.claimed_score is not None
    assert result.claimed_score < result.threshold


def test_calibration_and_score_pairs(known_vectors):
    templates = _templates(known_vectors)
    probes = [
        ("subject-a", known_vectors["subject-a"][0]),
        ("subject-b", known_vectors["subject-b"][0]),
    ]
    pairs = verification_score_pairs(templates, probes, metric="cosine")
    assert len(pairs["genuine"]) == 2
    assert len(pairs["impostor"]) == 2
    eer = calibrate_threshold(pairs["genuine"], pairs["impostor"], metric="cosine")
    assert eer["available"] is True
    report = evaluate_verification(templates, probes, metric="cosine", threshold=0.5)
    assert report["genuine_count"] == 2
    assert report["at_threshold"]["available"] is True


def test_empty_templates_and_dimension_mismatch(known_vectors):
    result = verify_claimed_identity(np.zeros(8), "subject-a", {}, metric="cosine")
    assert result.status == "unknown_identity"
    templates = _templates(known_vectors)
    with pytest.raises(ValueError):
        verify_claimed_identity(np.zeros(4), "subject-a", templates, metric="cosine")


def test_build_templates_from_records_rejects_mixed_dimensions(known_vectors):
    from app.ml.types import EmbeddingRecord

    records = [
        EmbeddingRecord(
            sample_id="one",
            subject_id="a",
            session_id="s1",
            vector=np.zeros(4, dtype=np.float32),
            model_name="test",
            model_version="1",
            dimension=4,
        ),
        EmbeddingRecord(
            sample_id="two",
            subject_id="b",
            session_id="s1",
            vector=np.zeros(5, dtype=np.float32),
            model_name="test",
            model_version="1",
            dimension=5,
        ),
    ]
    with pytest.raises(ValueError):
        build_enrollment_templates(records)

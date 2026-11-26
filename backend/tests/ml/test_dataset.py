"""Dataset discovery, validation, and leakage-safe split tests."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from app.ml.dataset import (
    DatasetError,
    InsufficientDataError,
    ManifestError,
    dataset_fingerprint,
    discover_dataset,
    generate_synthetic_dataset,
    generate_synthetic_embeddings,
    inspect_dataset_status,
    load_dataset,
    read_manifest,
    split_by_session,
    validate_dataset,
)
from app.ml.types import SampleRecord


def test_generated_synthetic_dataset_is_usable(synthetic_dataset):
    records, report = load_dataset(
        synthetic_dataset,
        check_images=True,
        check_duplicates=True,
        min_samples_per_class=2,
        min_classes=2,
    )
    assert report.is_usable
    assert report.sample_count == 24
    assert report.subject_count == 4
    assert report.session_count == 12
    assert len(records) == 24


def test_manifest_requires_required_columns(tmp_path):
    manifest = tmp_path / "manifest.csv"
    pd.DataFrame([{"sample_id": "x"}]).to_csv(manifest, index=False)
    with pytest.raises(ManifestError):
        read_manifest(manifest, tmp_path)


def test_validation_reports_missing_files_and_consent(tmp_path):
    missing = SampleRecord(
        sample_id="missing",
        subject_id="subject-a",
        session_id="session-1",
        image_path=tmp_path / "nope.png",
    )
    no_consent = SampleRecord(
        sample_id="no-consent",
        subject_id="subject-a",
        session_id="session-2",
        image_path=tmp_path / "nope.png",
        consent_granted=False,
    )
    report = validate_dataset([missing, no_consent], check_images=False, check_duplicates=False)
    assert not report.is_usable
    assert "missing" in report.missing_files
    assert "no-consent" in report.consent_violations


def test_duplicate_sample_ids_and_files_are_detected(synthetic_dataset):
    records, _ = discover_dataset(synthetic_dataset)
    duplicate_id = SampleRecord(
        sample_id=records[0].sample_id,
        subject_id=records[0].subject_id,
        session_id=records[0].session_id,
        image_path=records[1].image_path,
        relative_path=records[1].relative_path,
    )
    report = validate_dataset(
        [records[0], records[1], duplicate_id], check_images=False, check_duplicates=True
    )
    assert records[0].sample_id in report.duplicate_sample_ids
    assert report.duplicate_files


def test_unreadable_image_is_reported(tmp_path):
    image = tmp_path / "broken.png"
    image.write_bytes(b"not-an-image")
    record = SampleRecord(
        sample_id="broken",
        subject_id="subject-a",
        session_id="session-1",
        image_path=image,
    )
    report = validate_dataset([record], check_images=True, check_duplicates=False)
    assert "broken" in report.unreadable_files


def test_session_split_never_reuses_a_session(tmp_path):
    root = tmp_path / "split-dataset"
    generate_synthetic_dataset(
        root,
        subjects=4,
        sessions_per_subject=5,
        samples_per_session=2,
        image_size=80,
        seed=3,
    )
    records, report = load_dataset(root, check_images=False, check_duplicates=False)
    assert report.is_usable
    split = split_by_session(records, seed=7, min_samples_per_class=2)
    train_sessions = {record.session_id for record in split.train}
    validation_sessions = {record.session_id for record in split.validation}
    test_sessions = {record.session_id for record in split.test}
    assert train_sessions.isdisjoint(validation_sessions)
    assert train_sessions.isdisjoint(test_sessions)
    assert validation_sessions.isdisjoint(test_sessions)
    assert split.all_records


def test_split_rejects_too_few_sessions(tmp_path):
    root = tmp_path / "tiny-dataset"
    generate_synthetic_dataset(
        root, subjects=2, sessions_per_subject=3, samples_per_session=2, seed=1
    )
    records, _ = load_dataset(root, check_images=False, check_duplicates=False)
    collapsed = [
        SampleRecord(
            sample_id=record.sample_id,
            subject_id=record.subject_id,
            session_id="single-session",
            image_path=record.image_path,
            consent_granted=record.consent_granted,
            captured_at=record.captured_at,
            source=record.source,
            relative_path=record.relative_path,
        )
        for record in records
    ]
    with pytest.raises(InsufficientDataError):
        split_by_session(collapsed)


def test_dataset_fingerprint_is_stable(synthetic_dataset):
    records, _ = discover_dataset(synthetic_dataset)
    first = dataset_fingerprint(records)
    second = dataset_fingerprint(list(reversed(records)))
    assert first == second
    assert len(first) == 32


def test_dataset_status_is_cheap_and_reports_errors(tmp_path):
    status = inspect_dataset_status(tmp_path / "missing")
    assert status["is_usable"] is False
    assert status["errors"]


def test_synthetic_embeddings_are_deterministic_and_grouped():
    first = generate_synthetic_embeddings(
        subjects=3, sessions_per_subject=2, samples_per_session=2, dimension=12, seed=4
    )
    second = generate_synthetic_embeddings(
        subjects=3, sessions_per_subject=2, samples_per_session=2, dimension=12, seed=4
    )
    assert first.vectors.shape == (12, 12)
    assert (first.vectors == second.vectors).all()
    assert len(set(first.groups.tolist())) == 6


def test_folder_discovery_without_consent_is_rejected(tmp_path):
    image_path = tmp_path / "subject-a" / "session-1" / "frame.png"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"x")
    records, warnings = discover_dataset(tmp_path)
    assert records
    assert not records[0].consent_granted
    assert warnings == [] or isinstance(warnings, list)
    report = validate_dataset(records, check_images=False, check_duplicates=False)
    assert not report.is_usable


def test_dataset_error_for_missing_directory(tmp_path):
    with pytest.raises(DatasetError):
        discover_dataset(Path(tmp_path) / "does-not-exist")

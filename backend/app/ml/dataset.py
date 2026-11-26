"""Dataset discovery, consent checks, validation, and leakage-safe splitting.

A dataset is a directory containing a manifest (``manifest.csv`` or
``manifest.jsonl``) plus local images. Required manifest columns are:

``sample_id, subject_id, session_id, image_path, consent_granted``

Optional columns are ``captured_at`` and ``source``. Only consented samples are
accepted. Facial images and embeddings must stay in the ignored local data
directories and must never be committed.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

from app.ml.preprocessing import ImageReadError, read_image, write_image
from app.ml.types import DatasetSplit, DatasetValidationReport, SampleRecord

REQUIRED_COLUMNS = ("sample_id", "subject_id", "session_id", "image_path", "consent_granted")
MANIFEST_NAMES = ("manifest.csv", "manifest.jsonl", "manifest.json")
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


class DatasetError(RuntimeError):
    """Base error for dataset operations."""


class ManifestError(DatasetError):
    """Raised when a manifest is missing required structure."""


class InsufficientDataError(DatasetError):
    """Raised when there is not enough data for a safe train/validation/test split."""


@dataclass(frozen=True)
class SyntheticEmbeddingDataset:
    """A non-biometric synthetic dataset used by tests and notebooks."""

    vectors: np.ndarray
    labels: np.ndarray
    groups: np.ndarray
    sample_ids: list[str]

    def __len__(self) -> int:
        return int(self.vectors.shape[0])


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y", "granted"}


def _manifest_path(dataset_root: Path) -> Path | None:
    for name in MANIFEST_NAMES:
        candidate = dataset_root / name
        if candidate.is_file():
            return candidate
    return None


def read_manifest(
    manifest_path: str | Path,
    dataset_root: str | Path | None = None,
) -> tuple[list[SampleRecord], list[str]]:
    """Read a manifest and resolve image paths.

    Returns the valid-looking records plus row-level errors. Structural problems
    (missing required columns) raise :class:`ManifestError`.
    """

    path = Path(manifest_path)
    root = Path(dataset_root) if dataset_root is not None else path.parent
    if not path.is_file():
        raise ManifestError(f"Manifest does not exist: {path}")

    suffix = path.suffix.lower()
    try:
        if suffix == ".csv":
            frame = pd.read_csv(path, dtype=str, keep_default_na=False)
        elif suffix == ".jsonl":
            frame = pd.read_json(path, lines=True, dtype=str)
        elif suffix == ".json":
            frame = pd.read_json(path, dtype=str)
        else:
            raise ManifestError("Manifest must be CSV, JSON, or JSONL.")
    except ValueError as error:
        raise ManifestError(f"Manifest could not be parsed: {error}") from error

    missing_columns = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing_columns:
        raise ManifestError(f"Manifest is missing required columns: {', '.join(missing_columns)}")

    records: list[SampleRecord] = []
    errors: list[str] = []
    for index, row in frame.iterrows():
        values = {column: str(row[column]).strip() for column in REQUIRED_COLUMNS}
        empty = [column for column, value in values.items() if not value]
        if empty:
            errors.append(f"Row {index + 2}: empty required fields: {', '.join(empty)}")
            continue
        relative_path = values["image_path"].replace("\\", "/")
        image_path = Path(relative_path)
        if not image_path.is_absolute():
            image_path = root / image_path
        records.append(
            SampleRecord(
                sample_id=values["sample_id"],
                subject_id=values["subject_id"],
                session_id=values["session_id"],
                image_path=image_path,
                consent_granted=_parse_bool(values["consent_granted"]),
                captured_at=str(row.get("captured_at", "")).strip() or None,
                source=str(row.get("source", "manifest")).strip() or "manifest",
                relative_path=relative_path,
            )
        )
    return records, errors


def discover_dataset(dataset_root: str | Path) -> tuple[list[SampleRecord], list[str]]:
    """Load a manifest, or scan ``subject/session/image`` folders when absent.

    Folder scanning requires a ``consent.json`` file at the dataset root with a
    truthy ``consent_granted`` value. Without it, every scanned sample is marked
    as lacking consent and validation rejects the dataset.
    """

    root = Path(dataset_root)
    if not root.is_dir():
        raise DatasetError(f"Dataset directory does not exist: {root}")

    manifest = _manifest_path(root)
    if manifest is not None:
        return read_manifest(manifest, root)

    consent: dict[str, Any] = {}
    consent_file = root / "consent.json"
    if consent_file.is_file():
        import json

        try:
            loaded = json.loads(consent_file.read_text(encoding="utf-8"))
            consent = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            consent = {}

    records: list[SampleRecord] = []
    warnings: list[str] = []
    for image_path in sorted(root.rglob("*")):
        if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        relative = image_path.relative_to(root)
        parts = relative.parts
        if len(parts) >= 3:
            subject_id, session_id = parts[0], parts[1]
        elif len(parts) == 2:
            subject_id, session_id = parts[0], "default"
            warnings.append(f"{relative.as_posix()} uses a default capture session.")
        else:
            warnings.append(
                f"{relative.as_posix()} is not inside a subject folder and was skipped."
            )
            continue
        sample_id = f"{subject_id}__{session_id}__{image_path.stem}"
        records.append(
            SampleRecord(
                sample_id=sample_id,
                subject_id=subject_id,
                session_id=f"{subject_id}__{session_id}",
                image_path=image_path,
                consent_granted=_parse_bool(consent.get("consent_granted", False)),
                captured_at=str(consent.get("captured_at", "")).strip() or None,
                source=str(consent.get("source", "local-folder")),
                relative_path=relative.as_posix(),
            )
        )
    if not records:
        warnings.append("No images were found and no manifest was present.")
    return records, warnings


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_dataset(
    records: list[SampleRecord],
    *,
    check_images: bool = True,
    check_duplicates: bool = True,
    min_samples_per_class: int = 3,
    min_classes: int = 2,
    quality_settings: dict[str, float] | None = None,
) -> DatasetValidationReport:
    """Validate consent, files, decodability, duplicates, and class balance."""

    report = DatasetValidationReport(
        sample_count=len(records),
        min_samples_per_class=min_samples_per_class,
        min_classes=min_classes,
    )
    if not records:
        report.errors.append("Dataset contains no samples.")
        return report

    sample_id_counts = Counter(record.sample_id for record in records)
    report.duplicate_sample_ids = sorted(
        sample_id for sample_id, count in sample_id_counts.items() if count > 1
    )
    if report.duplicate_sample_ids:
        report.errors.append(
            f"Duplicate sample IDs: {', '.join(report.duplicate_sample_ids[:5])}"
        )

    hash_to_samples: dict[str, list[str]] = {}
    valid_sample_ids: set[str] = set()
    for record in records:
        if not record.consent_granted:
            report.consent_violations.append(record.sample_id)
            continue
        if not record.image_path.is_file():
            report.missing_files.append(record.sample_id)
            continue
        if check_images:
            try:
                image = read_image(record.image_path)
            except (ImageReadError, OSError):
                report.unreadable_files.append(record.sample_id)
                continue
            if quality_settings is not None:
                from app.ml.preprocessing import assess_quality

                quality = assess_quality(image, **quality_settings)
                if not quality.is_acceptable:
                    report.warnings.append(
                        f"{record.sample_id}: {' '.join(quality.reasons)}"
                    )
        if check_duplicates:
            digest = _file_sha256(record.image_path)
            hash_to_samples.setdefault(digest, []).append(record.sample_id)
        valid_sample_ids.add(record.sample_id)

    if report.consent_violations:
        report.errors.append(
            f"{len(report.consent_violations)} sample(s) lack recorded consent."
        )
    if report.missing_files:
        report.errors.append(f"{len(report.missing_files)} image file(s) are missing.")
    if report.unreadable_files:
        report.errors.append(f"{len(report.unreadable_files)} image file(s) cannot be decoded.")

    if check_duplicates:
        for samples in hash_to_samples.values():
            if len(samples) > 1:
                report.duplicate_files.append(", ".join(samples))
        if report.duplicate_files:
            report.errors.append(
                f"{len(report.duplicate_files)} duplicate image group(s) detected."
            )

    valid_records = [
        record
        for record in records
        if record.consent_granted
        and record.image_path.is_file()
        and record.sample_id not in report.unreadable_files
        and record.sample_id in valid_sample_ids
    ]
    report.valid_count = len(valid_records)
    report.class_counts = dict(Counter(record.subject_id for record in valid_records))
    report.subject_count = len(report.class_counts)
    sessions = {record.session_id for record in valid_records}
    report.session_count = len(sessions)
    report.session_counts = dict(Counter(record.session_id for record in valid_records))

    if report.subject_count < min_classes:
        report.errors.append(
            f"At least {min_classes} subjects are required; found {report.subject_count}."
        )
    for subject, count in report.class_counts.items():
        if count < min_samples_per_class:
            report.errors.append(
                f"Subject {subject} has {count} sample(s); "
                f"at least {min_samples_per_class} required."
            )
    if report.session_count < 3:
        report.warnings.append(
            "Fewer than three capture sessions are available; a leakage-safe "
            "train/validation/test split may not be possible."
        )
    subject_sessions: dict[str, set[str]] = {}
    for record in valid_records:
        subject_sessions.setdefault(record.subject_id, set()).add(record.session_id)
    for subject, subject_session_ids in subject_sessions.items():
        if len(subject_session_ids) < 2:
            report.warnings.append(f"Subject {subject} has only one capture session.")

    report.is_usable = not report.errors
    return report


def inspect_dataset_status(
    data_dir: str | Path,
    *,
    min_samples_per_class: int = 3,
    min_classes: int = 2,
) -> dict[str, Any]:
    """Cheap status for the admin dashboard (no image decoding or hashing)."""

    root = Path(data_dir)
    manifest = _manifest_path(root) if root.is_dir() else None
    result: dict[str, Any] = {
        "data_dir": str(root),
        "manifest_found": manifest is not None,
        "manifest_name": manifest.name if manifest is not None else None,
        "sample_count": 0,
        "subject_count": 0,
        "session_count": 0,
        "is_usable": False,
        "errors": [],
        "warnings": [],
    }
    if not root.is_dir():
        result["errors"].append("Dataset directory is not configured or does not exist.")
        return result
    try:
        records, load_warnings = discover_dataset(root)
        report = validate_dataset(
            records,
            check_images=False,
            check_duplicates=False,
            min_samples_per_class=min_samples_per_class,
            min_classes=min_classes,
        )
    except DatasetError as error:
        result["errors"].append(str(error))
        return result
    result.update(
        {
            "sample_count": report.sample_count,
            "subject_count": report.subject_count,
            "session_count": report.session_count,
            "is_usable": report.is_usable,
            "errors": [*load_warnings, *report.errors],
            "warnings": report.warnings,
        }
    )
    return result


def split_by_session(
    records: list[SampleRecord],
    *,
    test_size: float = 0.2,
    validation_size: float = 0.2,
    seed: int = 42,
    min_samples_per_class: int = 3,
) -> DatasetSplit:
    """Split records by capture session so frames from one session never leak.

    GroupShuffleSplit is used twice: first to isolate the test sessions, then to
    separate validation sessions from the remaining training sessions. The
    function raises :class:`InsufficientDataError` with actionable guidance when
    the dataset is too small or a subject is missing from training.
    """

    if not records:
        raise InsufficientDataError("No samples are available for splitting.")
    if not 0.0 < test_size < 1.0 or not 0.0 < validation_size < 1.0:
        raise InsufficientDataError("test_size and validation_size must be between 0 and 1.")
    if test_size + validation_size >= 1.0:
        raise InsufficientDataError("test_size + validation_size must be less than 1.")

    sessions = np.asarray([record.session_id for record in records], dtype=object)
    unique_sessions = sorted(set(sessions.tolist()))
    if len(unique_sessions) < 3:
        raise InsufficientDataError(
            "At least three capture sessions are required for train/validation/test "
            "separation. Collect more sessions per subject or generate a larger "
            "synthetic dataset."
        )

    indices = np.arange(len(records))
    splitter = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
    try:
        train_validation_indices, test_indices = next(splitter.split(indices, groups=sessions))
    except ValueError as error:
        raise InsufficientDataError(f"Test split failed: {error}") from error

    remaining_groups = sessions[train_validation_indices]
    relative_validation_size = validation_size / (1.0 - test_size)
    validation_splitter = GroupShuffleSplit(
        n_splits=1,
        test_size=relative_validation_size,
        random_state=seed + 1,
    )
    try:
        train_indices, validation_indices = next(
            validation_splitter.split(train_validation_indices, groups=remaining_groups)
        )
    except ValueError as error:
        raise InsufficientDataError(f"Validation split failed: {error}") from error

    train_records = [records[int(index)] for index in train_validation_indices[train_indices]]
    validation_records = [
        records[int(index)] for index in train_validation_indices[validation_indices]
    ]
    test_records = [records[int(index)] for index in test_indices]
    if not train_records or not validation_records or not test_records:
        raise InsufficientDataError("A split produced an empty partition.")

    all_subjects = {record.subject_id for record in records}
    train_subjects = {record.subject_id for record in train_records}
    missing_subjects = sorted(all_subjects - train_subjects)
    if missing_subjects:
        raise InsufficientDataError(
            "These subjects have no training samples after session splitting: "
            f"{', '.join(missing_subjects)}. Add more sessions per subject."
        )
    train_counts = Counter(record.subject_id for record in train_records)
    too_small = sorted(
        subject for subject, count in train_counts.items() if count < min_samples_per_class
    )
    if too_small:
        raise InsufficientDataError(
            "These subjects have too few training samples after session splitting: "
            f"{', '.join(too_small)}."
        )

    return DatasetSplit(
        train=train_records,
        validation=validation_records,
        test=test_records,
        seed=seed,
        train_sessions=tuple(sorted({record.session_id for record in train_records})),
        validation_sessions=tuple(
            sorted({record.session_id for record in validation_records})
        ),
        test_sessions=tuple(sorted({record.session_id for record in test_records})),
    )


def dataset_fingerprint(records: list[SampleRecord]) -> str:
    """Return a stable version string for a set of samples.

    File size and relative path are included; the value is intended for model
    metadata, not as a cryptographic proof of image content.
    """

    digest = hashlib.sha256()
    for record in sorted(records, key=lambda item: item.sample_id):
        size = record.image_path.stat().st_size if record.image_path.is_file() else 0
        digest.update(
            f"{record.sample_id}|{record.subject_id}|{record.session_id}|"
            f"{record.relative_path}|{size}".encode()
        )
    return digest.hexdigest()[:32]


def _draw_synthetic_sample(
    rng: np.random.Generator,
    *,
    base_color: tuple[int, int, int],
    shape: int,
    image_size: int,
    brightness: float,
    noise: float,
) -> np.ndarray:
    image = np.full((image_size, image_size, 3), base_color, dtype=np.float32)
    accent = tuple(int(max(0, min(255, value + rng.integers(-35, 36)))) for value in base_color)
    center = (int(rng.integers(30, image_size - 30)), int(rng.integers(30, image_size - 30)))
    if shape == 0:
        cv2.circle(image, center, int(rng.integers(14, 24)), accent, -1)
    elif shape == 1:
        x, y = center
        half = int(rng.integers(12, 22))
        cv2.rectangle(image, (x - half, y - half), (x + half, y + half), accent, -1)
    else:
        points = np.asarray(
            [
                [center[0], center[1] - 20],
                [center[0] - 18, center[1] + 16],
                [center[0] + 18, center[1] + 16],
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(image, [points], accent)
    image = image * brightness
    image += rng.normal(0.0, noise, image.shape)
    image = np.clip(image, 0, 255).astype(np.uint8)
    # A contrasting frame keeps the synthetic fixture above the contrast threshold
    # so quality checks exercise the pipeline instead of dropping a whole subject.
    border = 255 if float(np.mean(base_color)) < 128 else 0
    cv2.rectangle(image, (0, 0), (image_size - 1, image_size - 1), (border,) * 3, 4)
    cv2.putText(
        image,
        "SYNTHETIC",
        (5, image_size - 8),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.35,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )
    return image


def generate_synthetic_dataset(
    output_dir: str | Path,
    *,
    subjects: int = 8,
    sessions_per_subject: int = 4,
    samples_per_session: int = 4,
    image_size: int = 96,
    seed: int = 42,
) -> Path:
    """Create a clearly labeled non-biometric dataset for demos and tests.

    The images contain colored shapes and the word ``SYNTHETIC``; they are not
    faces and must not be described as biometric evaluation data.
    """

    if subjects < 2 or sessions_per_subject < 3 or samples_per_session < 1:
        raise DatasetError(
            "Synthetic data requires at least 2 subjects, 3 sessions, and 1 sample per session."
        )
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    rows: list[dict[str, Any]] = []
    palette = [
        (40, 60, 180),
        (180, 60, 40),
        (40, 160, 70),
        (150, 40, 150),
        (60, 170, 180),
        (190, 150, 40),
        (90, 90, 90),
        (200, 100, 140),
    ]
    start = datetime(2026, 1, 1, tzinfo=UTC)
    for subject_index in range(subjects):
        subject_id = f"synthetic-subject-{subject_index + 1:02d}"
        base_color = palette[subject_index % len(palette)]
        shape = subject_index % 3
        for session_index in range(sessions_per_subject):
            session_id = f"{subject_id}__session-{session_index + 1:02d}"
            brightness = float(rng.uniform(0.88, 1.12))
            for sample_index in range(samples_per_session):
                image = _draw_synthetic_sample(
                    rng,
                    base_color=base_color,
                    shape=shape,
                    image_size=image_size,
                    brightness=brightness,
                    noise=3.0,
                )
                relative_path = (
                    Path("images")
                    / subject_id
                    / f"session-{session_index + 1:02d}"
                    / f"sample-{sample_index + 1:02d}.png"
                )
                write_image(root / relative_path, image)
                captured_at = start + timedelta(
                    days=subject_index, hours=session_index, minutes=sample_index
                )
                rows.append(
                    {
                        "sample_id": (
                            f"{subject_id}__s{session_index + 1:02d}__{sample_index + 1:02d}"
                        ),
                        "subject_id": subject_id,
                        "session_id": session_id,
                        "image_path": relative_path.as_posix(),
                        "consent_granted": True,
                        "captured_at": captured_at.isoformat(),
                        "source": "synthetic",
                    }
                )
    frame = pd.DataFrame(rows)
    manifest_path = root / "manifest.csv"
    frame.to_csv(manifest_path, index=False)
    (root / "README.md").write_text(
        "# Synthetic non-biometric dataset\n\n"
        "Generated by `python -m app.ml.cli generate-synthetic`. These are colored\n"
        "shapes, not faces. Metrics from this dataset demonstrate the pipeline only\n"
        "and are not biometric accuracy results.\n",
        encoding="utf-8",
    )
    return manifest_path


def generate_synthetic_embeddings(
    *,
    subjects: int = 8,
    sessions_per_subject: int = 3,
    samples_per_session: int = 5,
    dimension: int = 128,
    seed: int = 42,
    noise: float = 0.28,
) -> SyntheticEmbeddingDataset:
    """Create clustered non-biometric vectors for notebooks and unit tests."""

    if subjects < 2 or sessions_per_subject < 1 or samples_per_session < 1:
        raise DatasetError("Synthetic embeddings need at least two subjects and one sample.")
    rng = np.random.default_rng(seed)
    vectors: list[np.ndarray] = []
    labels: list[str] = []
    groups: list[str] = []
    sample_ids: list[str] = []
    for subject_index in range(subjects):
        subject_id = f"synthetic-subject-{subject_index + 1:02d}"
        center = rng.normal(0.0, 1.0, dimension)
        center /= np.linalg.norm(center)
        for session_index in range(sessions_per_subject):
            session_id = f"{subject_id}__session-{session_index + 1:02d}"
            session_shift = rng.normal(0.0, noise / 3.0, dimension)
            for sample_index in range(samples_per_session):
                vector = center + session_shift + rng.normal(0.0, noise, dimension)
                vector /= np.linalg.norm(vector)
                vectors.append(vector.astype(np.float32))
                labels.append(subject_id)
                groups.append(session_id)
                sample_ids.append(f"{subject_id}__s{session_index + 1}__{sample_index + 1}")
    return SyntheticEmbeddingDataset(
        vectors=np.vstack(vectors),
        labels=np.asarray(labels, dtype=object),
        groups=np.asarray(groups, dtype=object),
        sample_ids=sample_ids,
    )


def load_dataset(
    dataset_root: str | Path,
    *,
    check_images: bool = True,
    check_duplicates: bool = True,
    min_samples_per_class: int = 3,
    min_classes: int = 2,
    quality_settings: dict[str, float] | None = None,
) -> tuple[list[SampleRecord], DatasetValidationReport]:
    """Discover and validate a dataset in one call."""

    records, load_warnings = discover_dataset(dataset_root)
    report = validate_dataset(
        records,
        check_images=check_images,
        check_duplicates=check_duplicates,
        min_samples_per_class=min_samples_per_class,
        min_classes=min_classes,
        quality_settings=quality_settings,
    )
    report.warnings = [*load_warnings, *report.warnings]
    return records, report

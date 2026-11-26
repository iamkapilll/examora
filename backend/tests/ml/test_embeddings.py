"""Embedding backend tests using only synthetic, non-biometric fixtures."""

from __future__ import annotations

import numpy as np
import pytest

from app.ml.dataset import discover_dataset, load_dataset
from app.ml.embeddings import (
    EmbeddingExtractionError,
    EmbeddingModelUnavailable,
    SyntheticEmbeddingExtractor,
    embedding_backend_status,
    extract_embeddings,
    get_embedding_extractor,
    l2_normalize,
    load_embedding_batch,
    pairwise_cosine_similarity,
    save_embedding_batch,
)
from app.ml.types import SampleRecord


def test_synthetic_extractor_is_deterministic_and_normalized():
    extractor = SyntheticEmbeddingExtractor(dimension=24, seed=3)
    image = np.zeros((64, 64, 3), dtype=np.uint8)
    image[10:40, 12:44] = (20, 160, 220)
    first = extractor.extract(image)
    second = extractor.extract(image)
    assert first.shape == (24,)
    assert np.allclose(first, second)
    assert np.isclose(np.linalg.norm(first), 1.0)
    assert extractor.info.dimension == 24


def test_synthetic_extractor_rejects_tiny_dimension():
    with pytest.raises(ValueError):
        SyntheticEmbeddingExtractor(dimension=4)


def test_backend_status_falls_back_to_synthetic_without_onnx(ml_settings):
    status = embedding_backend_status(ml_settings, backend="auto")
    assert status["effective_backend"] == "synthetic"
    assert status["real_model_available"] is False
    assert status["warnings"]


def test_requested_sface_without_files_is_unavailable(ml_settings):
    status = embedding_backend_status(ml_settings, backend="sface")
    assert status["effective_backend"] == "unavailable"
    with pytest.raises(EmbeddingModelUnavailable):
        get_embedding_extractor(ml_settings, backend="sface")


def test_extract_embeddings_from_synthetic_images(synthetic_dataset):
    records, report = load_dataset(
        synthetic_dataset, check_images=True, check_duplicates=False, min_samples_per_class=2
    )
    assert report.is_usable
    extractor = SyntheticEmbeddingExtractor(dimension=32, seed=2)
    batch = extract_embeddings(records, extractor)
    assert batch.vectors.shape[1] == 32
    assert len(batch) == len(records)
    assert batch.info.backend == "synthetic"
    assert np.allclose(np.linalg.norm(batch.vectors, axis=1), 1.0)


def test_extract_embeddings_skips_missing_files(tmp_path, synthetic_dataset):
    records, _ = discover_dataset(synthetic_dataset)
    missing = SampleRecord(
        sample_id="missing",
        subject_id="subject-a",
        session_id="session-1",
        image_path=tmp_path / "missing.png",
    )
    extractor = SyntheticEmbeddingExtractor(dimension=16)
    batch = extract_embeddings([missing, *records[:2]], extractor, skip_low_quality=False)
    assert len(batch) == 2
    assert batch.skipped[0]["sample_id"] == "missing"


def test_extract_embeddings_raises_when_everything_is_skipped(tmp_path):
    extractor = SyntheticEmbeddingExtractor(dimension=16)
    record = SampleRecord(
        sample_id="missing",
        subject_id="subject-a",
        session_id="session-1",
        image_path=tmp_path / "missing.png",
    )
    with pytest.raises(EmbeddingExtractionError):
        extract_embeddings([record], extractor)


def test_save_and_load_embedding_batch(tmp_path, embedding_batch):
    path = save_embedding_batch(embedding_batch, tmp_path / "embeddings.npz")
    loaded = load_embedding_batch(path)
    assert loaded.vectors.shape == embedding_batch.vectors.shape
    assert loaded.info.dimension == 16
    assert loaded.sample_ids == embedding_batch.sample_ids


def test_pairwise_similarity_and_normalization():
    vectors = np.asarray([[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    matrix = pairwise_cosine_similarity(vectors)
    assert matrix.shape == (3, 3)
    assert np.isclose(matrix[0, 1], 1.0)
    assert np.isclose(matrix[0, 2], 0.0)
    assert np.array_equal(l2_normalize(np.zeros(3, dtype=np.float32)), np.zeros(3))

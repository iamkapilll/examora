"""Preprocessing and quality-check tests."""

from __future__ import annotations

import numpy as np
import pytest

from app.ml.preprocessing import (
    FaceDetectorError,
    ImageReadError,
    InvalidImageError,
    assess_quality,
    compute_blur_score,
    decode_image_bytes,
    ensure_bgr_uint8,
    normalize_image,
    read_image,
    resize_image,
    to_bgr,
    to_rgb,
    validate_single_face,
    write_image,
)


def test_read_write_roundtrip_preserves_shape(tmp_path):
    image = np.zeros((40, 50, 3), dtype=np.uint8)
    image[:, :, 1] = 200
    path = write_image(tmp_path / "sample.png", image)
    loaded = read_image(path)
    assert loaded.shape == (40, 50, 3)
    assert loaded.dtype == np.uint8


def test_read_image_rejects_missing_and_corrupt_files(tmp_path):
    with pytest.raises(ImageReadError):
        read_image(tmp_path / "missing.png")
    corrupt = tmp_path / "corrupt.png"
    corrupt.write_bytes(b"not an image")
    with pytest.raises(ImageReadError):
        read_image(corrupt)


def test_decode_image_bytes_rejects_empty_payload():
    with pytest.raises(ImageReadError):
        decode_image_bytes(b"")


def test_rgb_bgr_conversion_roundtrip():
    image = np.zeros((5, 5, 3), dtype=np.uint8)
    image[..., 0] = 255
    rgb = to_rgb(image)
    assert rgb[0, 0, 2] == 255
    assert np.array_equal(to_bgr(rgb), image)


def test_resize_and_normalize_contract():
    image = np.full((20, 30, 3), 128, dtype=np.uint8)
    resized = resize_image(image, size=(16, 12))
    assert resized.shape == (12, 16, 3)
    normalized = normalize_image(resized)
    assert normalized.shape == (12, 16, 3)
    assert normalized.dtype == np.float32
    with pytest.raises(InvalidImageError):
        resize_image(image, size=(0, 10))


def test_ensure_bgr_uint8_accepts_grayscale_and_rejects_bad_shapes():
    gray = np.zeros((10, 10), dtype=np.uint8)
    assert ensure_bgr_uint8(gray).shape == (10, 10, 3)
    with pytest.raises(InvalidImageError):
        ensure_bgr_uint8(np.zeros((10,), dtype=np.uint8))


def test_quality_checks_flag_flat_and_dark_images():
    flat = np.full((60, 60, 3), 128, dtype=np.uint8)
    report = assess_quality(flat)
    assert not report.is_acceptable
    assert any("contrast" in reason.lower() for reason in report.reasons)
    assert compute_blur_score(flat) < 1.0

    dark = np.zeros((60, 60, 3), dtype=np.uint8)
    dark_report = assess_quality(dark)
    assert not dark_report.is_acceptable
    assert any("dark" in reason.lower() for reason in dark_report.reasons)


def test_single_face_validation_can_be_relaxed_for_synthetic_fixtures():
    checker = np.indices((80, 80)).sum(axis=0) % 2 * 255
    image = np.dstack([checker, checker, checker]).astype(np.uint8)
    relaxed = validate_single_face(image, detector="haar", require_face=False)
    assert relaxed.is_valid
    assert relaxed.face_count == 0


def test_strict_face_validation_fails_or_raises_without_a_detector():
    image = np.full((120, 120, 3), 200, dtype=np.uint8)
    try:
        result = validate_single_face(image, detector="haar", require_face=True)
    except FaceDetectorError:
        return
    assert not result.is_valid

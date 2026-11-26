"""Facial embedding extraction.

Two backends are provided:

* **SFace** - a real, lightweight 128-D ONNX embedding model from the OpenCV
  Zoo (Apache-2.0). It is paired with the YuNet face detector (MIT). Both files
  must be downloaded locally and are never committed.
* **Synthetic** - a deterministic image-statistics descriptor used only for
  tests, notebooks, and clearly labeled pipeline demonstrations. It is not a
  face-recognition model and must never be presented as biometric accuracy.

Embeddings are biometric-adjacent artifacts. Keep them inside the ignored
``backend/model-artifacts`` directory and delete them when consent is withdrawn.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from scipy.spatial.distance import cdist

from app.ml.config import MLSettings, get_ml_settings
from app.ml.preprocessing import (
    ImageReadError,
    assess_quality,
    ensure_bgr_uint8,
    read_image,
    resize_image,
    to_rgb,
)
from app.ml.types import (
    EmbeddingBatch,
    EmbeddingModelInfo,
    EmbeddingRecord,
    SampleRecord,
)

SFACE_SOURCE_URL = (
    "https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface"
)
YUNET_SOURCE_URL = (
    "https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet"
)
SFACE_LICENSE = "Apache-2.0"
YUNET_LICENSE = "MIT"


class EmbeddingError(RuntimeError):
    """Base error for embedding extraction."""


class EmbeddingModelUnavailable(EmbeddingError):
    """Raised when a requested real model file is missing."""


class NoFaceDetected(EmbeddingError):
    """Raised when no face is present in an image."""


class MultipleFacesDetected(EmbeddingError):
    """Raised when strict single-face mode finds more than one face."""


class EmbeddingExtractionError(EmbeddingError):
    """Raised when no samples could be embedded."""


class BaseEmbeddingExtractor(ABC):
    """Small interface shared by the real and synthetic backends."""

    @property
    @abstractmethod
    def info(self) -> EmbeddingModelInfo:
        raise NotImplementedError

    @abstractmethod
    def extract(self, image: np.ndarray, *, require_single_face: bool = True) -> np.ndarray:
        raise NotImplementedError

    def extract_batch(
        self, images: list[np.ndarray], *, require_single_face: bool = True
    ) -> np.ndarray:
        vectors = [
            self.extract(image, require_single_face=require_single_face) for image in images
        ]
        if not vectors:
            raise EmbeddingExtractionError("No images were supplied for embedding.")
        return np.vstack(vectors)


def l2_normalize(vector: np.ndarray) -> np.ndarray:
    """Return a unit-length float32 vector, or zeros when the norm is zero."""

    array = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(array))
    if norm == 0.0:
        return np.zeros_like(array)
    return array / norm


def l2_normalize_matrix(vectors: np.ndarray) -> np.ndarray:
    matrix = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0.0] = 1.0
    return matrix / norms


def pairwise_cosine_similarity(vectors: np.ndarray) -> np.ndarray:
    """Cosine similarity matrix for already-shaped embedding rows."""

    normalized = l2_normalize_matrix(vectors)
    return np.clip(normalized @ normalized.T, -1.0, 1.0)


def pairwise_euclidean_distance(vectors: np.ndarray) -> np.ndarray:
    """Euclidean distance matrix between embedding rows."""

    return cdist(np.asarray(vectors, dtype=np.float32), np.asarray(vectors, dtype=np.float32))


class SFaceEmbeddingExtractor(BaseEmbeddingExtractor):
    """OpenCV Zoo SFace 128-D embeddings with YuNet detection and alignment."""

    def __init__(
        self,
        sface_model_path: str | Path,
        yunet_model_path: str | Path,
        *,
        score_threshold: float = 0.9,
        nms_threshold: float = 0.3,
        top_k: int = 5000,
        require_single_face: bool = True,
    ) -> None:
        self.sface_model_path = Path(sface_model_path)
        self.yunet_model_path = Path(yunet_model_path)
        self.score_threshold = score_threshold
        self.nms_threshold = nms_threshold
        self.top_k = top_k
        self.require_single_face = require_single_face
        self._recognizer: Any | None = None
        self._detector: Any | None = None
        self._ensure_models()

    def _ensure_models(self) -> None:
        missing = [
            str(path)
            for path in (self.sface_model_path, self.yunet_model_path)
            if not path.is_file()
        ]
        if missing:
            raise EmbeddingModelUnavailable(
                "SFace/YuNet ONNX model files are missing: "
                f"{', '.join(missing)}. Run "
                "`python -m app.ml.cli download-models` from the backend directory."
            )

    def _ensure_loaded(self) -> None:
        if self._recognizer is None:
            self._recognizer = cv2.FaceRecognizerSF.create(str(self.sface_model_path), "")
        if self._detector is None:
            self._detector = cv2.FaceDetectorYN.create(
                str(self.yunet_model_path),
                "",
                (320, 320),
                self.score_threshold,
                self.nms_threshold,
                self.top_k,
            )

    @property
    def info(self) -> EmbeddingModelInfo:
        return EmbeddingModelInfo(
            name="SFace",
            version="2021dec",
            dimension=128,
            license=SFACE_LICENSE,
            source_url=SFACE_SOURCE_URL,
            backend="sface",
            notes=(
                "OpenCV Zoo SFace 128-D embedding aligned with YuNet. "
                "Calibrate thresholds on consented, real validation data."
            ),
        )

    def extract(self, image: np.ndarray, *, require_single_face: bool = True) -> np.ndarray:
        self._ensure_loaded()
        bgr = ensure_bgr_uint8(image)
        height, width = bgr.shape[:2]
        assert self._detector is not None
        assert self._recognizer is not None
        self._detector.setInputSize((width, height))
        _, detections = self._detector.detect(bgr)
        if detections is None or len(detections) == 0:
            raise NoFaceDetected("No face was detected for SFace embedding.")
        if len(detections) > 1 and (self.require_single_face and require_single_face):
            raise MultipleFacesDetected(
                "More than one face was detected; strict single-face mode rejects the image."
            )
        row = max(detections, key=lambda item: float(item[2]) * float(item[3]))
        aligned = self._recognizer.alignCrop(bgr, row)
        feature = np.asarray(self._recognizer.feature(aligned), dtype=np.float32).reshape(-1)
        if feature.shape[0] != 128:
            raise EmbeddingError(
                f"SFace returned {feature.shape[0]} dimensions; expected 128."
            )
        return l2_normalize(feature)


class SyntheticEmbeddingExtractor(BaseEmbeddingExtractor):
    """Deterministic non-biometric descriptor for tests and education.

    The descriptor is a random projection of a small RGB thumbnail. It is useful
    for exercising the full pipeline without facial images, but it has no
    identity semantics and must be labeled synthetic in every report.
    """

    def __init__(self, *, dimension: int = 128, seed: int = 42) -> None:
        if dimension < 8:
            raise ValueError("Synthetic embedding dimension must be at least 8.")
        self.dimension = dimension
        self.seed = seed
        rng = np.random.default_rng(seed)
        input_dimension = 32 * 32 * 3
        self._projection = rng.normal(
            0.0, 1.0 / np.sqrt(input_dimension), (input_dimension, dimension)
        ).astype(np.float32)

    @property
    def info(self) -> EmbeddingModelInfo:
        return EmbeddingModelInfo(
            name="examora-synthetic-descriptor",
            version="1.0.0",
            dimension=self.dimension,
            license="Not a biometric model (test/demo only)",
            source_url="local",
            backend="synthetic",
            notes=(
                "Random projection of a 32x32 RGB thumbnail. Used only for tests, "
                "notebooks, and clearly labeled pipeline demonstrations."
            ),
        )

    def extract(self, image: np.ndarray, *, require_single_face: bool = True) -> np.ndarray:
        del require_single_face  # Synthetic fixtures do not contain faces.
        thumbnail = resize_image(ensure_bgr_uint8(image), size=(32, 32))
        rgb = to_rgb(thumbnail).astype(np.float32) / 255.0
        flattened = (rgb.reshape(-1) - 0.5).astype(np.float32)
        vector = flattened @ self._projection
        return l2_normalize(vector)


def embedding_backend_status(
    settings: MLSettings | None = None,
    *,
    backend: str | None = None,
) -> dict[str, Any]:
    """Describe the requested and effective embedding backend without loading it."""

    resolved_settings = settings or get_ml_settings()
    requested = (backend or resolved_settings.embedding_backend).lower()
    if requested not in {"auto", "sface", "synthetic"}:
        raise ValueError("embedding backend must be auto, sface, or synthetic.")
    real_available = resolved_settings.real_embedding_available
    if requested == "sface":
        effective = "sface" if real_available else "unavailable"
    elif requested == "synthetic":
        effective = "synthetic"
    else:
        effective = "sface" if real_available else "synthetic"
    warnings: list[str] = []
    if effective == "synthetic":
        warnings.append(
            "The synthetic descriptor is active. It is not a facial recognition model; "
            "real biometric evaluation is pending."
        )
    if requested == "sface" and not real_available:
        warnings.append(
            "SFace was requested but the ONNX files are missing. "
            "Run `python -m app.ml.cli download-models`."
        )
    return {
        "requested_backend": requested,
        "effective_backend": effective,
        "real_model_available": real_available,
        "dimension": (
            resolved_settings.embedding_dimension
            if effective == "sface"
            else resolved_settings.synthetic_embedding_dimension
        ),
        "embedding_model": "SFace 2021dec" if effective == "sface" else "Synthetic descriptor",
        "license": SFACE_LICENSE if effective == "sface" else "Test/demo only",
        "source_url": SFACE_SOURCE_URL if effective == "sface" else "local",
        "detector": {
            "name": "YuNet 2023mar" if effective == "sface" else "none",
            "license": YUNET_LICENSE if effective == "sface" else "n/a",
            "source_url": YUNET_SOURCE_URL if effective == "sface" else "",
        },
        "warnings": warnings,
    }


def get_embedding_extractor(
    settings: MLSettings | None = None,
    *,
    backend: str | None = None,
) -> BaseEmbeddingExtractor:
    """Resolve the configured embedding backend.

    ``auto`` prefers SFace when both ONNX files exist, otherwise it falls back to
    the synthetic descriptor so development and tests remain usable offline.
    """

    resolved_settings = settings or get_ml_settings()
    requested = (backend or resolved_settings.embedding_backend).lower()
    if requested == "sface":
        return SFaceEmbeddingExtractor(
            resolved_settings.sface_model_file,
            resolved_settings.yunet_model_file,
        )
    if requested == "synthetic":
        return SyntheticEmbeddingExtractor(
            dimension=resolved_settings.synthetic_embedding_dimension,
            seed=resolved_settings.random_seed,
        )
    if requested == "auto":
        if resolved_settings.real_embedding_available:
            return SFaceEmbeddingExtractor(
                resolved_settings.sface_model_file,
                resolved_settings.yunet_model_file,
            )
        return SyntheticEmbeddingExtractor(
            dimension=resolved_settings.synthetic_embedding_dimension,
            seed=resolved_settings.random_seed,
        )
    raise ValueError("embedding backend must be auto, sface, or synthetic.")


def extract_embeddings(
    records: list[SampleRecord],
    extractor: BaseEmbeddingExtractor,
    *,
    validate_face: bool | None = None,
    skip_low_quality: bool = True,
    quality_settings: dict[str, float] | None = None,
    max_samples: int | None = None,
) -> EmbeddingBatch:
    """Read images, run quality/face checks, and return an embedding batch.

    Invalid samples are collected in ``batch.skipped`` instead of aborting the
    entire run. The caller can decide whether the remaining data is sufficient.
    """

    settings = get_ml_settings()
    quality_kwargs = quality_settings or {
        "min_blur_score": settings.min_blur_score,
        "min_brightness": settings.min_brightness,
        "max_brightness": settings.max_brightness,
        "min_contrast": settings.min_contrast,
    }
    if validate_face is None:
        validate_face = extractor.info.backend == "sface"

    selected = records[:max_samples] if max_samples is not None else records
    vectors: list[np.ndarray] = []
    labels: list[str] = []
    groups: list[str] = []
    sample_ids: list[str] = []
    skipped: list[dict[str, str]] = []

    for record in selected:
        try:
            image = read_image(record.image_path)
        except (ImageReadError, OSError) as error:
            skipped.append({"sample_id": record.sample_id, "reason": str(error)})
            continue
        quality = assess_quality(image, **quality_kwargs)
        if skip_low_quality and not quality.is_acceptable:
            skipped.append(
                {
                    "sample_id": record.sample_id,
                    "reason": "quality: " + " ".join(quality.reasons),
                }
            )
            continue
        if validate_face:
            try:
                from app.ml.preprocessing import validate_single_face

                face_check = validate_single_face(
                    image,
                    detector="yunet" if extractor.info.backend == "sface" else "haar",
                    require_face=extractor.info.backend == "sface",
                    yunet_model_path=settings.yunet_model_file,
                )
            except Exception as error:  # detector failures should skip, not crash a batch
                skipped.append({"sample_id": record.sample_id, "reason": str(error)})
                continue
            if not face_check.is_valid:
                skipped.append(
                    {
                        "sample_id": record.sample_id,
                        "reason": "face: " + " ".join(face_check.reasons),
                    }
                )
                continue
        try:
            vector = extractor.extract(image)
        except EmbeddingError as error:
            skipped.append({"sample_id": record.sample_id, "reason": str(error)})
            continue
        if vector.shape[0] != extractor.info.dimension:
            skipped.append(
                {
                    "sample_id": record.sample_id,
                    "reason": (
                        f"dimension mismatch: {vector.shape[0]} != "
                        f"{extractor.info.dimension}"
                    ),
                }
            )
            continue
        vectors.append(vector)
        labels.append(record.subject_id)
        groups.append(record.session_id)
        sample_ids.append(record.sample_id)

    if not vectors:
        raise EmbeddingExtractionError(
            "No images produced a valid embedding. Check quality, consent, and face detection."
        )
    return EmbeddingBatch(
        vectors=np.vstack(vectors).astype(np.float32),
        labels=np.asarray(labels, dtype=object),
        groups=np.asarray(groups, dtype=object),
        sample_ids=sample_ids,
        info=extractor.info,
        skipped=skipped,
    )


def embedding_records_from_batch(batch: EmbeddingBatch) -> list[EmbeddingRecord]:
    """Convert a batch to per-sample records for enrollment and inspection."""

    return [
        EmbeddingRecord(
            sample_id=batch.sample_ids[index],
            subject_id=str(batch.labels[index]),
            session_id=str(batch.groups[index]),
            vector=batch.vectors[index],
            model_name=batch.info.name,
            model_version=batch.info.version,
            dimension=batch.info.dimension,
        )
        for index in range(len(batch))
    ]


def save_embedding_batch(batch: EmbeddingBatch, path: str | Path) -> Path:
    """Save embeddings locally with ``allow_pickle=False``.

    The file is a private biometric-adjacent artifact and is ignored by Git.
    """

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        destination,
        vectors=batch.vectors,
        labels=np.asarray(batch.labels, dtype=str),
        groups=np.asarray(batch.groups, dtype=str),
        sample_ids=np.asarray(batch.sample_ids, dtype=str),
        info=np.asarray(json.dumps(batch.info.to_dict())),
        skipped=np.asarray(json.dumps(batch.skipped)),
    )
    return destination


def load_embedding_batch(path: str | Path) -> EmbeddingBatch:
    """Load an embedding batch saved by :func:`save_embedding_batch`."""

    source = Path(path)
    if not source.is_file():
        raise EmbeddingExtractionError(f"Embedding file does not exist: {source}")
    with np.load(source, allow_pickle=False) as data:
        info_data = json.loads(str(data["info"]))
        skipped = json.loads(str(data["skipped"])) if "skipped" in data else []
        info = EmbeddingModelInfo(
            name=str(info_data["name"]),
            version=str(info_data["version"]),
            dimension=int(info_data["dimension"]),
            license=str(info_data["license"]),
            source_url=str(info_data["source_url"]),
            backend=str(info_data["backend"]),
            notes=str(info_data.get("notes", "")),
        )
        return EmbeddingBatch(
            vectors=np.asarray(data["vectors"], dtype=np.float32),
            labels=np.asarray(data["labels"], dtype=object),
            groups=np.asarray(data["groups"], dtype=object),
            sample_ids=[str(value) for value in data["sample_ids"].tolist()],
            info=info,
            skipped=list(skipped),
        )

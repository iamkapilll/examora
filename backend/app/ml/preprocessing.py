"""OpenCV-based image reading, quality checks, and single-face validation.

The functions are intentionally pure: they accept a NumPy image or a local path
and return plain dataclasses. This makes the same code usable from the CLI,
notebooks, tests, and the future Phase 3 capture pipeline.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.ml.types import FaceBox, FaceValidation, QualityReport


class ImageReadError(ValueError):
    """Raised when an image file cannot be decoded."""


class InvalidImageError(ValueError):
    """Raised when a NumPy array is not a valid BGR uint8 image."""


class FaceDetectorError(RuntimeError):
    """Raised when the requested OpenCV face detector cannot be created."""


def read_image(path: str | Path, flags: int = cv2.IMREAD_COLOR) -> np.ndarray:
    """Read a local image as a BGR uint8 array.

    ``cv2.imdecode`` is used instead of ``cv2.imread`` because it handles
    non-ASCII Windows paths reliably.
    """

    image_path = Path(path)
    if not image_path.is_file():
        raise ImageReadError(f"Image file does not exist: {image_path}")
    try:
        buffer = np.fromfile(str(image_path), dtype=np.uint8)
    except OSError as error:
        raise ImageReadError(f"Image file could not be read: {image_path}") from error
    if buffer.size == 0:
        raise ImageReadError(f"Image file is empty: {image_path}")
    image = cv2.imdecode(buffer, flags)
    if image is None:
        raise ImageReadError(f"Image file could not be decoded: {image_path}")
    return ensure_bgr_uint8(image)


def decode_image_bytes(data: bytes, flags: int = cv2.IMREAD_COLOR) -> np.ndarray:
    """Decode in-memory image bytes for future Phase 3 upload integration."""

    if not data:
        raise ImageReadError("Image bytes are empty.")
    buffer = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(buffer, flags)
    if image is None:
        raise ImageReadError("Image bytes could not be decoded.")
    return ensure_bgr_uint8(image)


def write_image(path: str | Path, image: np.ndarray) -> Path:
    """Write a BGR image using an extension-derived encoder."""

    image_path = Path(path)
    image_path.parent.mkdir(parents=True, exist_ok=True)
    extension = image_path.suffix.lower() or ".png"
    success, buffer = cv2.imencode(extension, ensure_bgr_uint8(image))
    if not success:
        raise ImageReadError(f"Image could not be encoded as {extension}.")
    buffer.tofile(str(image_path))
    return image_path


def ensure_bgr_uint8(image: np.ndarray) -> np.ndarray:
    """Validate and normalize an image to three-channel BGR uint8."""

    if not isinstance(image, np.ndarray):
        raise InvalidImageError("Image must be a NumPy array.")
    if image.size == 0 or image.ndim < 2:
        raise InvalidImageError("Image array is empty or malformed.")
    if image.dtype != np.uint8:
        if np.issubdtype(image.dtype, np.floating):
            image = np.clip(image, 0.0, 1.0) * 255.0
        image = np.clip(image, 0, 255).astype(np.uint8)
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    elif image.shape[2] == 4:
        image = cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
    elif image.shape[2] != 3:
        raise InvalidImageError("Image must have one, three, or four channels.")
    return image


def to_rgb(image: np.ndarray) -> np.ndarray:
    """Convert an OpenCV BGR image to RGB for display and color analysis."""

    return cv2.cvtColor(ensure_bgr_uint8(image), cv2.COLOR_BGR2RGB)


def to_bgr(image: np.ndarray) -> np.ndarray:
    """Convert an RGB image back to OpenCV BGR order."""

    return cv2.cvtColor(ensure_bgr_uint8(image), cv2.COLOR_RGB2BGR)


def resize_image(
    image: np.ndarray,
    size: tuple[int, int] = (112, 112),
    interpolation: int = cv2.INTER_AREA,
) -> np.ndarray:
    """Resize to ``(width, height)`` while preserving the BGR uint8 contract."""

    if size[0] <= 0 or size[1] <= 0:
        raise InvalidImageError("Target image size must be positive.")
    return cv2.resize(ensure_bgr_uint8(image), size, interpolation=interpolation)


def normalize_image(
    image: np.ndarray,
    mean: tuple[float, float, float] = (0.5, 0.5, 0.5),
    std: tuple[float, float, float] = (0.5, 0.5, 0.5),
) -> np.ndarray:
    """Scale pixel values to float32 and apply channel-wise normalization."""

    if any(value == 0 for value in std):
        raise InvalidImageError("Normalization standard deviation cannot be zero.")
    rgb = to_rgb(image).astype(np.float32) / 255.0
    mean_array = np.asarray(mean, dtype=np.float32)
    std_array = np.asarray(std, dtype=np.float32)
    return (rgb - mean_array) / std_array


def _grayscale(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(ensure_bgr_uint8(image), cv2.COLOR_BGR2GRAY)


def compute_blur_score(image: np.ndarray) -> float:
    """Return the variance of the Laplacian; lower values mean blurrier images."""

    return float(cv2.Laplacian(_grayscale(image), cv2.CV_64F).var())


def compute_brightness(image: np.ndarray) -> float:
    """Return mean grayscale intensity in the 0-255 range."""

    return float(np.mean(_grayscale(image)))


def compute_contrast(image: np.ndarray) -> float:
    """Return the grayscale standard deviation as a simple contrast measure."""

    return float(np.std(_grayscale(image)))


def assess_quality(
    image: np.ndarray,
    *,
    min_blur_score: float = 50.0,
    min_brightness: float = 35.0,
    max_brightness: float = 225.0,
    min_contrast: float = 10.0,
) -> QualityReport:
    """Check blur, exposure, and contrast before expensive embedding work."""

    bgr = ensure_bgr_uint8(image)
    height, width = bgr.shape[:2]
    blur_score = compute_blur_score(bgr)
    brightness = compute_brightness(bgr)
    contrast = compute_contrast(bgr)
    reasons: list[str] = []
    if blur_score < min_blur_score:
        reasons.append("Image appears blurry.")
    if brightness < min_brightness:
        reasons.append("Image is too dark.")
    if brightness > max_brightness:
        reasons.append("Image is too bright.")
    if contrast < min_contrast:
        reasons.append("Image has very low contrast.")
    return QualityReport(
        width=width,
        height=height,
        blur_score=blur_score,
        brightness=brightness,
        contrast=contrast,
        is_acceptable=not reasons,
        reasons=tuple(reasons),
    )


@lru_cache(maxsize=1)
def _haar_face_detector() -> cv2.CascadeClassifier:
    cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    classifier = getattr(cv2, "CascadeClassifier", None)
    if classifier is None:
        raise FaceDetectorError(
            "This OpenCV build does not include CascadeClassifier. Use the YuNet "
            "detector for real face checks."
        )
    detector = classifier(str(cascade_path))
    if detector.empty():
        raise FaceDetectorError("OpenCV Haar cascade could not be loaded.")
    return detector


def detect_faces_haar(
    image: np.ndarray,
    *,
    scale_factor: float = 1.1,
    min_neighbors: int = 5,
    min_size: tuple[int, int] = (30, 30),
) -> list[FaceBox]:
    """Detect frontal faces with OpenCV's bundled Haar cascade."""

    gray = _grayscale(image)
    detections = _haar_face_detector().detectMultiScale(
        gray,
        scaleFactor=scale_factor,
        minNeighbors=min_neighbors,
        minSize=min_size,
    )
    faces: list[FaceBox] = []
    for x, y, width, height in detections:
        faces.append(FaceBox(int(x), int(y), int(width), int(height)))
    return faces


def detect_faces_yunet_raw(
    image: np.ndarray,
    model_path: str | Path,
    *,
    score_threshold: float = 0.9,
    nms_threshold: float = 0.3,
    top_k: int = 5000,
) -> np.ndarray:
    """Return raw YuNet rows so SFace can align a face crop.

    Each row contains ``x, y, width, height``, ten landmark coordinates, and a
    confidence score. Keeping the raw row is required by
    ``cv2.FaceRecognizerSF.alignCrop``.
    """

    model_file = Path(model_path)
    if not model_file.is_file():
        raise FaceDetectorError(f"YuNet model is missing: {model_file}")
    bgr = ensure_bgr_uint8(image)
    height, width = bgr.shape[:2]
    detector = cv2.FaceDetectorYN.create(
        str(model_file), "", (width, height), score_threshold, nms_threshold, top_k
    )
    detector.setInputSize((width, height))
    _, detections = detector.detect(bgr)
    if detections is None:
        return np.empty((0, 15), dtype=np.float32)
    return np.asarray(detections, dtype=np.float32)


def detect_faces_yunet(
    image: np.ndarray,
    model_path: str | Path,
    *,
    score_threshold: float = 0.9,
    nms_threshold: float = 0.3,
    top_k: int = 5000,
) -> list[FaceBox]:
    """Detect faces with YuNet when the ONNX model is available.

    YuNet is the detector paired with SFace in the OpenCV Zoo. It is more
    accurate than Haar for real webcam frames, but the ONNX file is optional so
    the rest of the pipeline remains usable offline.
    """

    detections = detect_faces_yunet_raw(
        image,
        model_path,
        score_threshold=score_threshold,
        nms_threshold=nms_threshold,
        top_k=top_k,
    )
    faces: list[FaceBox] = []
    for row in detections:
        x, y, face_width, face_height = (int(value) for value in row[:4])
        score = float(row[14]) if len(row) > 14 else 1.0
        faces.append(FaceBox(x, y, face_width, face_height, score))
    return faces


def validate_single_face(
    image: np.ndarray,
    *,
    detector: str = "haar",
    require_face: bool = True,
    min_face_ratio: float = 0.03,
    yunet_model_path: str | Path | None = None,
) -> FaceValidation:
    """Require at most one reasonably sized face.

    ``require_face=False`` is used for clearly labeled synthetic/non-biometric
    fixtures where a real face is not expected.
    """

    if detector == "haar":
        try:
            faces = detect_faces_haar(image)
        except FaceDetectorError as error:
            if require_face:
                raise
            return FaceValidation(
                face_count=0,
                faces=(),
                is_valid=True,
                reasons=(f"Face detection skipped for a non-biometric fixture: {error}",),
            )
    elif detector == "yunet":
        if yunet_model_path is None:
            raise FaceDetectorError("A YuNet model path is required for the yunet detector.")
        faces = detect_faces_yunet(image, yunet_model_path)
    else:
        raise FaceDetectorError(f"Unsupported face detector: {detector}")

    bgr = ensure_bgr_uint8(image)
    image_area = float(bgr.shape[0] * bgr.shape[1])
    reasons: list[str] = []
    if not faces:
        if require_face:
            reasons.append("No face was detected.")
    elif len(faces) > 1:
        reasons.append("More than one face was detected.")
    else:
        face_ratio = faces[0].area / image_area if image_area else 0.0
        if face_ratio < min_face_ratio:
            reasons.append("The detected face is too small in the frame.")
    return FaceValidation(
        face_count=len(faces),
        faces=tuple(faces),
        is_valid=not reasons,
        reasons=tuple(reasons),
    )


def crop_face(image: np.ndarray, box: FaceBox, *, margin: float = 0.2) -> np.ndarray:
    """Crop a face with a small margin while keeping coordinates in bounds."""

    bgr = ensure_bgr_uint8(image)
    height, width = bgr.shape[:2]
    margin_x = int(box.width * margin)
    margin_y = int(box.height * margin)
    x1 = max(0, box.x - margin_x)
    y1 = max(0, box.y - margin_y)
    x2 = min(width, box.x + box.width + margin_x)
    y2 = min(height, box.y + box.height + margin_y)
    if x2 <= x1 or y2 <= y1:
        raise InvalidImageError("Face box does not overlap the image.")
    return bgr[y1:y2, x1:x2].copy()


def prepare_face_crop(
    image: np.ndarray,
    box: FaceBox,
    *,
    size: tuple[int, int] = (112, 112),
    margin: float = 0.2,
) -> np.ndarray:
    """Crop and resize a face for a 112x112 embedding model input."""

    return resize_image(crop_face(image, box, margin=margin), size=size)


def preprocess_for_embedding(
    image: np.ndarray,
    *,
    size: tuple[int, int] = (112, 112),
) -> np.ndarray:
    """Resize a BGR image to the model input size without changing its dtype."""

    return resize_image(ensure_bgr_uint8(image), size=size)


def image_statistics(image: np.ndarray) -> dict[str, Any]:
    """Return descriptive statistics used by EDA and dataset quality reports."""

    bgr = ensure_bgr_uint8(image)
    quality = assess_quality(bgr)
    return {
        "width": quality.width,
        "height": quality.height,
        "channels": int(bgr.shape[2]),
        "dtype": str(bgr.dtype),
        "blur_score": quality.blur_score,
        "brightness": quality.brightness,
        "contrast": quality.contrast,
        "is_acceptable": quality.is_acceptable,
        "quality_reasons": list(quality.reasons),
    }

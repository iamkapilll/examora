"""Webcam frame decoding and validation.

Frames arrive as a single base64 string (optionally a data URL) and are never
written to disk. Validation rejects oversized, malformed, or implausibly small
images before any model runs.
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass

import numpy as np

from app.ml.preprocessing import (
    ImageReadError,
    decode_image_bytes,
    ensure_bgr_uint8,
)
from app.proctoring.config import ProctoringSettings, get_proctoring_settings


class FrameValidationError(ValueError):
    """Raised when a submitted frame is not acceptable for analysis."""


@dataclass(frozen=True)
class FramePayload:
    """A validated BGR frame ready for detection."""

    image: np.ndarray
    width: int
    height: int
    size_bytes: int
    content_type: str

    def to_dict(self) -> dict[str, object]:
        return {
            "width": self.width,
            "height": self.height,
            "size_bytes": self.size_bytes,
            "content_type": self.content_type,
        }


_MAGIC = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
)


def _detect_content_type(data: bytes) -> str:
    for prefix, content_type in _MAGIC:
        if data.startswith(prefix):
            return content_type
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise FrameValidationError("Frame must be a JPEG, PNG, or WebP image.")


def decode_frame(
    data: str,
    *,
    settings: ProctoringSettings | None = None,
) -> FramePayload:
    """Decode and validate one base64 frame.

    The payload size is checked before decoding and again after base64 decoding,
    so an attacker cannot force a large allocation by lying about the length.
    """

    resolved = settings or get_proctoring_settings()
    if not isinstance(data, str) or not data.strip():
        raise FrameValidationError("Frame data is empty.")

    encoded = data.strip()
    if encoded.startswith("data:"):
        header, separator, encoded = encoded.partition(",")
        if not separator or "base64" not in header:
            raise FrameValidationError("Frame data URL must be base64 encoded.")

    # base64 is ~4/3 of the decoded size; cap before allocating the buffer.
    if len(encoded) > (resolved.max_frame_bytes * 4) // 3 + 64:
        raise FrameValidationError(f"Frame exceeds the {resolved.max_frame_bytes} byte limit.")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise FrameValidationError("Frame is not valid base64 data.") from error

    if not raw:
        raise FrameValidationError("Frame data is empty.")
    if len(raw) > resolved.max_frame_bytes:
        raise FrameValidationError(f"Frame exceeds the {resolved.max_frame_bytes} byte limit.")
    content_type = _detect_content_type(raw)

    try:
        image = decode_image_bytes(raw)
    except ImageReadError as error:
        raise FrameValidationError("Frame could not be decoded as an image.") from error
    image = ensure_bgr_uint8(image)
    height, width = image.shape[:2]
    if width < resolved.min_frame_dimension or height < resolved.min_frame_dimension:
        raise FrameValidationError("Frame is smaller than the minimum supported dimension.")
    if width > resolved.max_frame_dimension or height > resolved.max_frame_dimension:
        raise FrameValidationError("Frame is larger than the maximum supported dimension.")

    return FramePayload(
        image=np.ascontiguousarray(image),
        width=width,
        height=height,
        size_bytes=len(raw),
        content_type=content_type,
    )

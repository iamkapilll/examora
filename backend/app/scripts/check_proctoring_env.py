"""Verify local Phase 3 model and native-runtime availability without camera data."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

import cv2
import numpy as np

from app.ml.config import get_ml_settings
from app.ml.embeddings import SFaceEmbeddingExtractor
from app.proctoring.config import get_proctoring_settings
from app.proctoring.landmarks import FaceLandmarkerService


def main() -> int:
    try:
        mediapipe_version = version("mediapipe")
    except PackageNotFoundError:
        print("MediaPipe is not installed. Install backend/requirements-proctoring.txt.")
        return 1

    if not hasattr(cv2, "FaceRecognizerSF") or not hasattr(cv2, "FaceDetectorYN"):
        print("The installed OpenCV build lacks SFace or YuNet APIs.")
        return 1

    ml_settings = get_ml_settings()
    if not ml_settings.real_embedding_available:
        print(
            "SFace and YuNet model artifacts are missing. "
            "Run the Phase 2 model download command."
        )
        return 1
    landmarker_settings = get_proctoring_settings()
    if not landmarker_settings.effective_landmarker_path.is_file():
        print("The face_landmarker.task model artifact is missing.")
        return 1

    extractor = SFaceEmbeddingExtractor(
        ml_settings.sface_model_file,
        ml_settings.yunet_model_file,
    )
    extractor._ensure_loaded()
    landmarker = FaceLandmarkerService(landmarker_settings)
    try:
        # A blank, generated frame only checks that the task graph runs. It does
        # not validate identity accuracy, thresholds, or real-camera behavior.
        smoke = landmarker.detect(np.zeros((160, 160, 3), dtype=np.uint8))
    finally:
        landmarker.close()

    if smoke.status != "no_landmarks":
        print(f"MediaPipe Tasks smoke check returned {smoke.status!r}.")
        return 1
    print(
        f"Runtime ready: MediaPipe {mediapipe_version}, OpenCV {cv2.__version__}, "
        "SFace 128-D, YuNet, and FaceLandmarker Tasks."
    )
    print("Synthetic blank-frame smoke only; no camera or biometric accuracy validation was run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

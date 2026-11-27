"""Phase 3 computer-vision and proctoring engine.

The package is deliberately split by responsibility:

* ``config``      - thresholds, retention, and model paths.
* ``crypto``      - authenticated encryption for biometric templates.
* ``frame``       - webcam frame decoding and validation.
* ``detection``   - YuNet face detection with structured states.
* ``landmarks``   - MediaPipe FaceLandmarker wrapper.
* ``head_pose``   - yaw/pitch/roll from facial landmarks.
* ``gaze``        - approximate iris-based gaze estimate.
* ``audio``       - browser-supplied audio level classification.
* ``browser``     - browser activity event validation.
* ``rules``       - debounced observational rule engine.
* ``enrollment``  - consented real-SFace enrollment.
* ``verification``- owned, calibration-gated identity verification.
* ``sessions``    - proctoring session lifecycle.
* ``events``      - persistence, deduplication, and human review.
* ``service``     - frame-analysis orchestration.

Every signal produced here is observational. Nothing in this package accuses a
student, assigns a penalty, or terminates a session automatically.
"""

from app.proctoring.config import ProctoringSettings, get_proctoring_settings

__all__ = ["ProctoringSettings", "get_proctoring_settings"]

# Computer vision engine

The Phase 3 vision pipeline reuses Phase 2 image-quality and YuNet/SFace components. It
does not save the input frame or expose biometric templates in an API response.

## Frame path

1. The browser samples a JPEG frame after explicit consent and sends base64 to the owned
   session endpoint.
2. The API checks base64 size, decoded size, image signature, dimensions, and image decode.
3. YuNet detects face boxes and the existing OpenCV quality checks estimate blur,
   brightness, contrast, and face size.
4. For a single usable face, MediaPipe FaceLandmarker Tasks produces normalized face
   landmarks. The local task model returns up to 478 points, including iris points.
5. OpenCV `solvePnP` estimates yaw, pitch, and roll from six landmarks and a generic 3D face
   model. No camera intrinsics are available, so the result is approximate.
6. Gaze uses the iris center relative to eye corners and eyelids. It is a coarse direction
   estimate, not eye tracking or an intent classifier.
7. The rule engine applies duration and cooldown thresholds. Eligible results become
   neutral, reviewable events.

## Result states

YuNet returns `single_face`, `no_face`, `multiple_faces`, `poor_quality`, or `unavailable`.
MediaPipe and derived signals carry explicit availability/status fields. If a model is
missing or fails, the API reports that state rather than fabricating a detection or
falling back to a synthetic face descriptor.

The browser draws YuNet boxes over its local preview using the API response. Diagnostic
panels show only values actually returned by the backend. The UI does not invent sample
events or measurements.

## Model requirements

- SFace ONNX: local `backend/model-artifacts/models/sface.onnx`, 128 dimensions.
- YuNet ONNX: local `backend/model-artifacts/models/yunet.onnx`.
- MediaPipe FaceLandmarker bundle: local
  `backend/model-artifacts/models/face_landmarker.task`.
- Artifacts are downloaded or supplied locally; they are not committed.

The official Face Landmarker Tasks documentation describes the Python task API and the
478-point output. The pinned model URL is the one used by Google's MediaPipe Tasks sample:
[Face Landmarker guide](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker),
[official model URL in the MediaPipe sample](https://github.com/google-ai-edge/mediapipe-samples-web/blob/main/src/tasks/face-landmarker.ts).

## Validation boundary

The local smoke check confirms that the model files load and a generated blank image runs
through the MediaPipe graph. It does not measure face-match accuracy, false accept/reject
rates, demographic performance, webcam reliability, or head-pose/gaze accuracy. Real
biometric evaluation and threshold calibration remain prerequisites for enabling
operational identity verification.

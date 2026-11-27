# Phase 3: Computer vision and human-reviewed proctoring

Phase 3 adds explicit-consent webcam analysis, optional real-SFace enrollment,
approximate face landmarks/head pose/gaze, browser activity signals, derived audio-level
signals, session history, and administrator review. It records observations only. It does
not decide that misconduct occurred, apply penalties, or end an examination.

## Activation boundaries

- A student must accept the current biometric consent policy before webcam capture or
  enrollment. Consent can be withdrawn at any time.
- Frames are sampled from the browser, processed in memory by the API, and discarded.
  No continuous video or audio is recorded.
- Enrollment requires the real SFace model and produces a 128-dimensional embedding. The
  synthetic Phase 2 descriptor is rejected at the enrollment boundary.
- Operational identity verification remains off. Both
  `PROCTORING_OPERATIONAL_VERIFICATION_ENABLED` and
  `PROCTORING_VERIFICATION_CALIBRATION_APPROVED` must be explicitly enabled to run it;
  neither is enabled in the provided configuration. Do not approve it without consented
  real-data evaluation and documented threshold calibration.
- Face presence, pose, gaze, audio, and browser signals are approximate observations for a
  person to review. They are not proof of misconduct.

## Windows PowerShell setup

Run commands from the repository root unless a `Set-Location backend` line is shown.
Python 3.12, Node.js 22.12 or later, and the existing `backend/.venv` are expected.

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -r requirements-proctoring.txt
.\.venv\Scripts\python.exe -m app.ml.cli download-models

$modelDir = Join-Path (Get-Location) "model-artifacts\models"
New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
Invoke-WebRequest `
  -Uri "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task" `
  -OutFile (Join-Path $modelDir "face_landmarker.task")

.\.venv\Scripts\python.exe -m app.scripts.check_proctoring_env
```

`requirements-ml.txt` installs OpenCV headless 5.1.0.95. MediaPipe 1.2.3 is installed
without dependencies so pip does not replace that package with another OpenCV distribution.
The installed OpenCV build was checked for `FaceRecognizerSF` and `FaceDetectorYN`; the
MediaPipe Tasks landmarker was loaded and run on a generated blank frame. MediaPipe's wheel
metadata still lists `opencv-contrib-python`, `absl-py`, and `sounddevice`; those packages
are not used by this Tasks flow. The runtime check above is the compatibility check for
this pinned environment. It is not a real-face accuracy test.

Create `backend/.env` from `backend/.env.example`, then set the database URL and JWT secret.
Production must also set a dedicated high-entropy `BIOMETRIC_ENCRYPTION_KEY` of at least
32 characters. Model artifacts, local environment files, and biometric data are ignored by
Git.

## Apply the database migration

Migration `0003_create_proctoring` is additive and follows
`0002_create_ml_models`. It creates consent, enrollment, session, and event tables and
indexes; it does not alter or delete existing rows. From `backend`, inspect the configured
database revision before upgrading:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

The current revision must be `0002_create_ml_models` before this migration, or
`0003_create_proctoring` if it has already been applied. Do not stamp an unknown database
revision. For this implementation, Neon was inspected at `0002_create_ml_models`; after
fixing a PostgreSQL enum creation issue, the additive migration applied successfully and
the final revision check returned `0003_create_proctoring (head)`. Offline PostgreSQL SQL
generation and a complete in-memory SQLite migration also succeeded.

## Start the API and frontend

Open a PowerShell window for the API:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Open another window for Next.js:

```powershell
Set-Location frontend
npm ci
npm run dev -- --port 3001
```

The browser uses the existing same-origin `/api` rewrite and the HttpOnly JWT cookie.
Mutating requests include the existing CSRF header.

## Manual walkthrough

1. Sign in as a student and open `/proctoring`.
2. Read and accept the consent notice. Camera permission is requested only after you
   choose camera preview or enrollment/session controls.
3. Select a camera and check its preview. Enrollment is optional and requires the local
   YuNet and SFace models.
4. Start a session. The UI shows real face detection state, available head-pose/gaze
   diagnostics, frame status, and events returned by the API. Optional microphone permission
   sends only derived RMS/peak numbers.
5. End the session explicitly. The student's recorded session and observation timeline
   remain visible in session history.
6. Sign in as an administrator and open `/admin/proctoring`. Filter the recorded sessions
   and events, open session details, then update the review status and note.
7. Withdraw consent to delete the stored enrollment and stop any active capture session.

## Test and verification commands

Run from `backend`:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check app tests alembic\versions\0003_create_proctoring.py
```

Run from `frontend`:

```powershell
npm run test
npm run lint
npm run typecheck
npm run build
```

Backend tests use an in-memory SQLite database and generated image fixtures. Frontend tests
mock API and browser behavior. The separate local model smoke check loads SFace, YuNet, and
MediaPipe and processes a blank frame. No real webcam, real student face, enrollment
accuracy, or demographic performance evaluation was run.

## Limitations

- Keep the application and database deployment revision aligned; Neon is currently at
  `0003_create_proctoring`.
- Operational identity verification is gated pending consented real-data evaluation and
  threshold calibration.
- Browser signals are best-effort and can be unavailable or bypassed by other devices.
- Head pose uses generic camera intrinsics; gaze uses approximate iris geometry.
- API rate limits are in-process and reset on restart; production multi-worker deployments
  should use a shared limiter.
- Retention cleanup is explicit. Run the administrator cleanup endpoint or schedule the
  documented cleanup operation in the deployment environment.

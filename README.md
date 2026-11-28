# Examora AI

### Machine Learning-Powered Examination and Intelligent Proctoring Platform

Examora AI is a full-stack assessment platform with a session-aware machine-learning workflow, consent-based computer-vision diagnostics, and a secure examination lifecycle.

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-App_Router-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-Frontend-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-ML-F7931E?logo=scikitlearn&logoColor=white)](https://scikit-learn.org/)
[![OpenCV](https://img.shields.io/badge/OpenCV-Computer_Vision-5C3EE8?logo=opencv&logoColor=white)](https://opencv.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)

<p align="center">
  <img src="docs/screenshots/machine-learning-model-registry.png" alt="Examora AI administrator machine-learning workspace comparing registered KNN, SVM, Random Forest, and Logistic Regression models; the displayed run uses synthetic features." width="100%" />
</p>
<p align="center"><em>Actual model registry and evaluation interface. The selected evaluation uses a synthetic descriptor; its scores are workflow demonstrations, not biometric accuracy.</em></p>

## Table of contents

- [Project overview](#project-overview)
- [Key features](#key-features)
- [Technology stack](#technology-stack)
- [System architecture](#system-architecture)
- [Machine learning engine](#machine-learning-engine)
- [Computer vision and proctoring](#computer-vision-and-proctoring)
- [Examination platform](#examination-platform)
- [Application screenshots](#application-screenshots)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [API documentation](#api-documentation)
- [Testing and engineering quality](#testing-and-engineering-quality)
- [Security and privacy](#security-and-privacy)
- [Known limitations](#known-limitations)
- [Author](#author)

## Project overview

Online assessments need more than a timer and a question form. They need reliable examination state, fair grading workflows, secure account boundaries, and understandable monitoring signals. Examora AI brings those concerns together in one application.

The project combines a Python machine-learning pipeline for consented facial-image experiments, computer-vision tools for optional proctoring diagnostics, and a Next.js examination experience backed by a versioned FastAPI API. It emphasizes reproducible evaluation, server-authoritative exam state, and human review instead of automatic judgments.

## Key features

### Machine learning engine

- Consent-aware dataset discovery, validation, and image-quality checks.
- OpenCV preprocessing and 128-dimensional embedding interfaces for SFace and a clearly labeled synthetic development descriptor.
- Session-grouped train, validation, and test splits to reduce capture-session leakage.
- Scikit-learn pipelines for K-Nearest Neighbors, Support Vector Machines, Random Forest, and Logistic Regression.
- Group-aware hyperparameter search, evaluation reports, model artifact integrity checks, and a persistent model registry.

### Computer vision and intelligent proctoring

- Optional YuNet face detection and MediaPipe Face Landmarker diagnostics.
- Approximate head-pose and iris-position-based gaze indicators.
- Frame-quality measurements and browser-side microphone-level analysis.
- Best-effort browser focus, tab visibility, and fullscreen observations.
- Consent-gated sessions with neutral, reviewable events for a human administrator.

### Examination management

- Administrator-managed question banks and examination authoring.
- Single-choice, multiple-choice, true/false, short-answer, and long-answer questions.
- Scheduling, student assignment, publishing checks, and immutable question snapshots.
- Server-timed attempts, revision-aware autosave, reconnect recovery, and submission.

### Real-time monitoring

- Cookie-authenticated student-attempt and administrator-monitoring WebSockets.
- Attempt, connection, and proctoring observation updates.
- REST and PostgreSQL remain authoritative if a socket disconnects.

### Grading and results

- Automatic grading for objective questions.
- Administrator grading and feedback for short and long answers.
- Separate result publication and configurable answer-release timing.
- Examination and question analytics based on stored attempts.

### Authentication and security

- Role-aware student and administrator access enforced by the API.
- Argon2 password hashing, expiring JWTs in HttpOnly cookies, and CSRF protection.
- Safe response schemas that keep password hashes and biometric templates out of API responses.

## Technology stack

| Area | Implemented technologies |
| --- | --- |
| Frontend | Next.js App Router, React, TypeScript, Tailwind CSS, shadcn/ui, Lucide |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, Uvicorn |
| Machine learning | NumPy, Pandas, SciPy, scikit-learn, Joblib, Matplotlib, Seaborn |
| Computer vision | OpenCV, YuNet, SFace, MediaPipe Tasks, Pillow |
| Database | PostgreSQL with Psycopg 3; SQLite is used for isolated automated tests |
| Real-time communication | Authenticated FastAPI WebSockets |
| Authentication | Argon2, PyJWT, HttpOnly cookies, double-submit CSRF tokens |
| Testing and quality | Pytest, httpx, Vitest, React Testing Library, Ruff, ESLint, TypeScript |
| Development tools | Alembic migrations, Jupyter notebooks, npm |

## System architecture

The student and administrator workspaces are routes within one Next.js application. Browser REST calls use a same-origin Next.js rewrite to FastAPI; WebSocket clients connect to the authenticated FastAPI socket routes. Application modules share the backend process and PostgreSQL database.

See the [architecture guide](docs/ARCHITECTURE.md) for the route and data-flow details.

~~~mermaid
flowchart LR
  subgraph Browser[Browser]
    Student[Student workspace]
    Admin[Administrator workspace]
  end

  subgraph Web[Next.js frontend]
    App[App Router and typed API client]
    Proxy[Same-origin API rewrite]
  end

  subgraph API[FastAPI backend]
    Auth[Authentication and role checks]
    Exams[Examination engine]
    ML[Machine learning services]
    Vision[Computer vision and proctoring]
    Sockets[Authenticated WebSocket routes]
  end

  DB[(PostgreSQL)]
  Student --> App
  Admin --> App
  App --> Proxy
  Proxy -->|REST /api/v1| Auth
  Proxy --> Exams
  Proxy --> ML
  Proxy -->|Consented sampled frames and signals| Vision
  App -->|WebSocket /ws/v1| Sockets
  Sockets --> Exams
  Auth --> DB
  Exams --> DB
  ML --> DB
  Vision --> DB
~~~

## Machine learning engine

The ML code is a reproducible experimentation and model-management workflow, not an operational identity-verification service.

1. **Prepare data:** discover CSV, JSONL, or JSON manifests (or an explicitly consented subject/session directory layout), validate consent and image availability, and summarize the dataset with NumPy and Pandas.
2. **Preprocess images:** decode and resize images with OpenCV, convert color channels where required, and record blur, brightness, contrast, and face-count quality outcomes.
3. **Extract features:** use the real OpenCV SFace model for 128-dimensional embeddings when available. A separate synthetic descriptor supports tests and demonstrations only.
4. **Prevent split leakage:** group samples by capture session for training, validation, and test partitions.
5. **Train and tune:** compose StandardScaler with K-Nearest Neighbors, Support Vector Machines, Random Forest, or Logistic Regression. Group-aware cross-validation tunes parameters against macro F1 without searching test sessions.
6. **Evaluate:** report accuracy, precision, recall, F1, confusion matrices, one-vs-rest FAR/FRR, ROC-AUC when valid, latency, overfitting diagnostics, and split provenance.
7. **Register artifacts:** persist Joblib model files with JSON metadata and SHA-256 integrity checks; store model and evaluation metadata in PostgreSQL for the administrator workspace.

### Example evaluation and its boundary

The repository's stored **examora-knn-tuned** report uses a **synthetic** 128-dimensional descriptor with 30 training samples. Its recorded train, validation, and test accuracy are each **100%**, while test macro F1 is **0.50**. The result demonstrates the pipeline and reporting behavior on synthetic data; it does not establish real-world biometric accuracy, fairness, or verification reliability. The other registered classifier families are also shown in the model comparison workspace.

The administrator API exposes model status and stored evaluation metadata. It does not expose public face-identification endpoints or run inference as a side effect of reading model metadata.

More detail is available in the [ML pipeline](docs/ML_PIPELINE.md), [dataset guide](docs/DATASET_GUIDE.md), and [model evaluation guide](docs/MODEL_EVALUATION.md).

~~~mermaid
flowchart LR
  Data[Manifest and consented local images]
  Validate[Dataset validation and quality report]
  Preprocess[OpenCV decode, resize, quality checks, YuNet face gate]
  Embed{Embedding backend}
  SFace[SFace real 128-D embeddings]
  Synthetic[Synthetic demo descriptor]
  Split[Capture-session grouped split]
  Train[Scaler and classifier pipeline]
  Tune[Group-aware hyperparameter search]
  Evaluate[Train, validation, test evaluation]
  Registry[Joblib artifact, JSON metadata, SHA-256, PostgreSQL registry]
  UI[Administrator model and evaluation view]

  Data --> Validate --> Preprocess --> Embed
  Embed --> SFace --> Split
  Embed --> Synthetic --> Split
  Split --> Train --> Tune --> Evaluate --> Registry --> UI
~~~

## Computer vision and proctoring

The computer-vision path samples webcam frames only during an explicitly consented session. Frames are validated and analyzed in memory by the API; raw frames are discarded rather than stored as event records.

- **OpenCV and YuNet** decode and inspect frames, detect faces, return face-count states, and provide bounding boxes for the local preview.
- **SFace** supports optional real-image enrollment and 128-dimensional template generation when the required model files are installed.
- **MediaPipe Face Landmarker** supplies facial landmarks. OpenCV solvePnP estimates yaw, pitch, and roll from a generic face model; camera intrinsics are unavailable, so pose is approximate.
- **Approximate gaze** uses iris position relative to eye corners and eyelids. It is not eye tracking or an intent classifier.
- **Frame quality diagnostics** expose brightness, blur, contrast, and face-size measurements with explicit availability and rejection states.
- **Audio and browser observations** include derived RMS/peak audio levels, microphone availability, tab visibility, window focus, and fullscreen changes. Audio is not recorded or transcribed.
- **Rule-based events** use duration and cooldown rules and are retained as review cues for administrators.

Proctoring observations are not proof of cheating. They do not automatically accuse a student, deduct marks, reject identity, or terminate an examination. Operational biometric identity verification is disabled pending real, consented dataset evaluation and threshold calibration. Synthetic features are refused for real biometric decisions.

The proctoring screenshot below keeps the app's captured diagnostic labels visible while masking the webcam preview and account identity for privacy.

See the [computer-vision guide](docs/COMPUTER_VISION.md), [proctoring engine](docs/PROCTORING_ENGINE.md), and [privacy and retention guide](docs/PROCTORING_PRIVACY.md).

## Examination platform

Administrators create question banks, write or update questions, compose examinations, configure schedules and attempt limits, assign students, and publish only after server-side validation. Publishing creates the immutable question snapshot used for attempts.

Students can access only examinations assigned to their account. The attempt workspace uses server timestamps for timing, saves answer revisions over REST, restores active attempts after refresh, and submits or expires attempts under server-side lifecycle rules. Objective answers are graded automatically; short and long answers wait for administrator grading. Results are visible to students only after an administrator publishes them, and correct answers are withheld until the configured release time.

The [examination workflow](docs/EXAMINATION_WORKFLOW.md), [grading engine](docs/GRADING_ENGINE.md), and [WebSocket design](docs/WEBSOCKET_ARCHITECTURE.md) document those boundaries in more detail.

~~~mermaid
stateDiagram-v2
  [*] --> Draft
  Draft --> Published: Admin publishes validated exam
  Published --> Active: Scheduled start reached
  Active --> Completed: Exam window ends or admin completes
  Completed --> Archived: Admin archives
  Archived --> [*]

  state Attempt {
    [*] --> Ready
    Ready --> InProgress: Authorized start in schedule window
    InProgress --> InProgress: Autosave and reconnect
    InProgress --> Submitted: Student submits
    InProgress --> Expired: Server deadline reached
    Submitted --> Grading: Objective auto-grade
    Expired --> Grading: Objective auto-grade
    Grading --> ResultsPending: Manual grading complete
    ResultsPending --> ResultsPublished: Administrator publishes
    ResultsPublished --> [*]
  }
  Attempt: Assigned student attempt
~~~

## Application screenshots

All screenshots are authentic captures from the application. Privacy-sensitive regions were masked in the local copies: account fields, the webcam preview, student identity, individual attempt details, and result values. Masking preserves the original PNG dimensions and leaves non-sensitive interface content unchanged.

### Administration and access

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/admin-monitoring-overview.png" alt="Administrator examination monitoring view with no examination selected and an empty recent-observations panel." width="100%" /><br /><sub>Administrator monitoring overview</sub></td>
    <td align="center"><img src="docs/screenshots/admin-sign-in.png" alt="Examora administrator sign-in page with account field contents masked." width="100%" /><br /><sub>Administrator sign-in</sub></td>
  </tr>
</table>

### Student experience

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/student-examination-dashboard.png" alt="Student examination dashboard with account identity, attempt status, and schedule details masked." width="100%" /><br /><sub>Assigned examination workspace</sub></td>
    <td align="center"><img src="docs/screenshots/student-sign-in.png" alt="Examora student sign-in page with account field contents masked." width="100%" /><br /><sub>Student sign-in</sub></td>
  </tr>
</table>

<p align="center"><img src="docs/screenshots/student-result-review.png" alt="Student result detail interface with account identity, grade values, answer text, and feedback masked." width="85%" /></p>
<p align="center"><em>Result review layout; individual score, answer, feedback, and account details are redacted.</em></p>

### Computer vision and proctoring

<p align="center"><img src="docs/screenshots/computer-vision-proctoring-session.png" alt="Live proctoring interface with the webcam preview and account identity masked; the captured face-count, approximate head-pose, and gaze diagnostics remain visible." width="100%" /></p>
<p align="center"><em>The preview is hidden for privacy. Visible diagnostic labels are from the original application capture.</em></p>

### Examination management and monitoring

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/examination-management.png" alt="Administrator examination list with its schedule and student-count columns masked." width="100%" /><br /><sub>Examination scheduling and management</sub></td>
    <td align="center"><img src="docs/screenshots/live-examination-monitoring.png" alt="Administrator live examination monitoring workspace with individual student and attempt details masked." width="100%" /><br /><sub>Live attempt monitoring</sub></td>
  </tr>
</table>

## Project structure

~~~text
examora-ai/
├── backend/
│   ├── app/
│   │   ├── api/routes/       # Auth, admin, ML, proctoring, exams, WebSockets
│   │   ├── core/             # Settings, security, logging
│   │   ├── exams/            # Exam catalog, attempts, grading, real-time state
│   │   ├── ml/               # Data, preprocessing, training, evaluation, registry
│   │   ├── proctoring/       # Detection, landmarks, pose, gaze, events, sessions
│   │   ├── models/           # SQLAlchemy data models
│   │   └── schemas/          # Pydantic request/response schemas
│   ├── alembic/versions/     # Additive database migrations
│   └── tests/                # Auth, ML, proctoring, examination and WebSocket tests
├── frontend/
│   └── src/
│       ├── app/              # Next.js route entry points
│       ├── components/       # Role workspaces and UI components
│       └── lib/              # Typed API, exam schedule, proctoring clients
├── docs/                     # Public implementation and workflow documentation
│   └── screenshots/          # Privacy-reviewed application screenshots
└── README.md
~~~

## Getting started

### Prerequisites

- Python 3.12
- Node.js 22.12 or newer and npm
- PostgreSQL reserved for local development
- Git


### Clone and install

Clone the repository and enter its directory before setting up the project.

~~~powershell
git clone https://github.com/iamkapilll/examora-ai.git
Set-Location examora-ai

py -3.12 -m venv backend\.venv

backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-ml.txt
backend\.venv\Scripts\python.exe -m pip install --no-deps -r backend\requirements-proctoring.txt
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
~~~

### Configure environment variables

~~~powershell
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
~~~

If `backend\.env` already exists, do not overwrite it. Configure the database URL, a high-entropy JWT signing secret, and local-development cookie settings in that ignored file. Keep production credentials out of source control.

For PostgreSQL, use a dedicated development database rather than a production or shared student database.


### Configure and migrate PostgreSQL

After setting the required local environment values, apply the checked-in Alembic migrations:

~~~powershell
Set-Location backend
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
~~~

### Download computer-vision model files

Model weights are not committed. The CLI downloads checksum-verified YuNet and SFace ONNX files into the ignored model-artifact directory. MediaPipe's Face Landmarker task bundle is downloaded separately:

~~~powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.ml.cli download-models

$modelDir = Join-Path (Get-Location) "model-artifacts\models"
New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
Invoke-WebRequest -Uri "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task" -OutFile (Join-Path $modelDir "face_landmarker.task")

.\.venv\Scripts\python.exe -m app.scripts.check_proctoring_env
~~~

Real face enrollment requires real SFace/YuNet models. Synthetic descriptors are for tests and demonstrations only. Identity verification remains disabled.

### Create an administrator account

The administrator tool prompts interactively; credentials are never hardcoded:

~~~powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.scripts.create_admin
~~~

Public registration creates student accounts only.

### Start the backend and frontend

In one PowerShell window:

~~~powershell
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
~~~

In another window:

~~~powershell
Set-Location frontend
npm ci
npm run dev -- --hostname 127.0.0.1 --port 3001
~~~

Open http://localhost:3001. The Next.js rewrite forwards same-origin /api/* requests to the backend at http://127.0.0.1:8001. Health checks are available at /health and /ready.

## API documentation

- Swagger UI: http://localhost:8001/docs
- ReDoc: http://localhost:8001/redoc

Main endpoint groups:

| Group | Routes | Purpose |
| --- | --- | --- |
| Authentication | /api/v1/auth/* | CSRF bootstrap, student registration, sign-in/out, current profile |
| Administrator | /api/v1/admin/* | Overview and administrator examination operations |
| Machine learning | /api/v1/ml/* | Dataset/runtime status, registered models, stored evaluation metadata |
| Proctoring | /api/v1/proctoring/*, /api/v1/admin/proctoring/* | Consent, enrollment metadata, sessions, observations, human review |
| Student examinations | /api/v1/exams/*, /api/v1/attempts/*, /api/v1/results/* | Assigned exams, attempts, autosave, submission, published results |
| Examination administration | /api/v1/admin/exams/*, /api/v1/admin/question-banks/*, /api/v1/admin/attempts/* | Authoring, assignments, monitoring, grading, result publication, analytics |
| Real-time | /ws/v1/exams/attempts/{attempt_id}, /ws/v1/admin/exams/{exam_id}/monitoring | Authenticated attempt and monitoring updates |

See the [API reference](docs/API_DOCUMENTATION.md) for methods, access rules, and lifecycle behavior.

## Testing and engineering quality

The repository includes backend tests for authentication, ML data preparation/training/evaluation/inference guards, proctoring signals and APIs, examination lifecycle, grading, and WebSocket authorization. Frontend tests cover authentication and protected routes, question-bank and examination flows, proctoring UI, and schedule logic.

The latest recorded verification for this repository snapshot completed **137 backend tests** and **22 frontend tests**. Ruff, ESLint, TypeScript checking, and the frontend production build also passed.

~~~powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check app tests

Set-Location ..\frontend
npm test
npm run lint
npm run typecheck
npm run build
~~~

Backend test fixtures use an isolated in-memory SQLite database; they do not seed or connect to the configured PostgreSQL service.

## Security and privacy

- Passwords are hashed with Argon2. Signed access JWTs are short-lived and held in HttpOnly cookies rather than JavaScript-readable response data.
- State-changing authentication requests require a matching CSRF cookie and X-CSRF-Token header. FastAPI reloads the active account and enforces student/admin permissions on protected routes.
- Student-facing attempt responses omit correct answers. Published results are scoped to their owner; answer keys are released only after the configured release time.
- Webcam capture requires explicit consent. Frames are sampled for in-memory analysis and discarded; raw webcam images and audio are not persisted by the monitoring flow.
- Enrolled face templates are encrypted at rest. Consent withdrawal deletes enrollment and stops active capture. Proctoring retention defaults are configurable; cleanup is an explicit administrator operation.
- Face, gaze, pose, audio-level, and browser-focus events are observations for human review only. They do not change grades or terminate attempts.
- Local environment files, database artifacts, model weights, and private datasets are excluded from version control. Use dedicated development secrets and databases.

Read [proctoring privacy and retention](docs/PROCTORING_PRIVACY.md) and the [examination engine](docs/EXAMINATION_ENGINE.md) before adapting the system for real students.

## Known limitations

- **Synthetic ML results are not biometric evidence.** The current synthetic dataset is small and intentionally easy to separate. Real-world accuracy, FAR/FRR, subgroup performance, and calibrated thresholds require a sufficiently large, consented dataset and independent evaluation.
- **Biometric identity verification remains disabled.** It must not be enabled until real-data evaluation and threshold calibration are completed and reviewed.
- **Pose and gaze are approximate.** The pose model lacks camera intrinsics; iris-relative gaze is coarse and can vary with camera, lighting, and user movement.
- **Browser signals are best-effort.** They cannot observe other devices or provide tamper-proof proof of misconduct.
- **WebSocket fanout is process-local.** Current real-time connection state is designed for a single API process; multi-worker deployment needs shared coordination.
- **Production readiness is not established.** Deployment security, recovery, backup/restore, retention operations, accessibility, and capacity need environment-specific validation.

## Author

**Kapil Dev Chaudhary**

AI Engineering | Machine Learning | Software Engineering
[GitHub](https://github.com/iamkapilll)

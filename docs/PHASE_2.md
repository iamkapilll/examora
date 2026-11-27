# Phase 2: Machine-learning engine

Phase 2 adds a complete, auditable machine-learning pipeline to Examora AI without
enabling live proctoring. It covers dataset validation, OpenCV preprocessing, facial
embeddings, four Scikit-learn classifiers, session-separated evaluation, claimed-identity
verification, model registration, an administrator workspace, teaching notebooks, and
tests.

> **Scope boundary:** Phase 2 does **not** run webcams, manage examinations, accuse or
> penalise students, or expose a public facial-identification API. Training never runs
> inside an HTTP request. All model and dataset artifacts stay in ignored local
> directories. Real biometric evaluation is still pending because no consented facial
> samples are available in this repository.

## What is included

| Area | Delivered |
| --- | --- |
| Dataset | Manifest discovery, consent checks, file/decoding checks, duplicate detection, class/session balance, EDA reports |
| Preprocessing | OpenCV BGR/RGB, resize, normalization, blur/brightness/contrast checks, YuNet single-face validation |
| Embeddings | OpenCV Zoo **SFace** 128-D (Apache-2.0) with **YuNet** (MIT), plus a deterministic synthetic descriptor for tests and notebooks |
| Classifiers | KNN (primary), SVM, Random Forest, Logistic Regression with `StandardScaler` pipelines |
| Training | Session-separated train/validation/test split, GroupKFold/StratifiedGroupKFold cross-validation, training-time measurement, over/underfitting diagnosis |
| Tuning | `GridSearchCV` on training sessions only, macro-F1 selection, untouched test set |
| Evaluation | Accuracy, macro/weighted precision-recall-F1, confusion matrix, per-subject metrics, FAR/FRR, ROC-AUC where valid, inference latency |
| Verification | Claimed-identity verification with cosine/Euclidean scores, configurable thresholds, margin checks, unknown/inconclusive outcomes |
| Registry | Joblib artifact, SHA-256, version, algorithm, hyperparameters, embedding/dataset/training/evaluation metadata, PostgreSQL row, safe local loading |
| API | Admin-only status, model list, model detail, evaluation; internal inference service for Phase 3 |
| Frontend | Protected `/admin/ml` workspace with live status, dataset readiness, model list/detail, measured metrics, algorithm catalog |
| Teaching | Eight executable notebooks using synthetic non-biometric data |
| Tests | Dataset, preprocessing, embeddings, training, prediction, evaluation, verification, serialization, unknown rejection, ML API, admin authorization |

## Architecture

```text
consented images + manifest
          │
          ▼
 app/ml/dataset.py  ──► validation, EDA, session split
          │
          ▼
 app/ml/preprocessing.py ──► quality checks, BGR/RGB, resize
          │
          ▼
 app/ml/embeddings.py ──► SFace 128-D or synthetic descriptor
          │
          ▼
 app/ml/train.py ──► KNN / SVM / Random Forest / Logistic Regression
          │
          ├──► app/ml/tune.py       (GridSearchCV on training sessions)
          ├──► app/ml/evaluate.py   (held-out metrics, FAR/FRR, latency)
          └──► app/ml/verification.py (claimed identity)
          │
          ▼
 app/ml/model_registry.py ──► Joblib artifact + PostgreSQL metadata
          │
          ├──► app/api/routes/ml.py   (admin metadata API)
          ├──► app/services/ml_inference.py (internal Phase 3 service)
          └──► frontend /admin/ml
```

## Folder structure

```text
backend/
  app/ml/
    __init__.py
    config.py            ML settings and safe paths
    types.py             shared dataclasses
    utils.py             JSON-safe helpers, slugs, timestamps
    preprocessing.py     OpenCV image contract and quality checks
    dataset.py           manifest discovery, validation, synthetic data, splitting
    analysis.py          EDA tables and plots
    embeddings.py        SFace / synthetic embedding backends
    train.py             pipelines, splits, cross-validation, comparison
    tune.py              GridSearchCV
    evaluate.py          metrics, error rates, ROC-AUC, latency, reports
    predict.py           trusted artifact save/load, internal prediction
    verification.py      claimed-identity verification, identification
    model_registry.py    PostgreSQL metadata and artifact lifecycle
    cli.py               command-line entry points
  app/models/ml_model.py SQLAlchemy model
  app/schemas/ml.py      Pydantic response schemas
  app/api/routes/ml.py   admin-only endpoints
  app/services/ml_inference.py internal inference service
  alembic/versions/0002_create_ml_models.py
  notebooks/             eight beginner-friendly notebooks
  tests/ml/              ML test suite
  ml-data/               ignored local datasets
  model-artifacts/       ignored local artifacts and reports
  requirements-ml.txt    pinned ML dependencies
docs/
  PHASE_2.md
  ML_FUNDAMENTALS.md
  ML_PIPELINE.md
  MODEL_EVALUATION.md
  DATASET_GUIDE.md
```

## Prerequisites

- The existing `backend\.venv` with Python 3.12.
- The Phase 1 database configuration (Neon PostgreSQL or another PostgreSQL instance).
- Node.js 22.12+ for the frontend.
- Optional: the SFace and YuNet ONNX files for real embeddings.

Install the pinned ML dependencies into the existing environment. Do not create a second
virtual environment:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
```

`requirements-ml.txt` pins NumPy, Pandas, Scikit-learn, SciPy, OpenCV headless, Pillow,
Matplotlib, Seaborn, Joblib, Jupyter, and IPykernel.

## Embedding model

The real backend is **OpenCV Zoo SFace** (`face_recognition_sface_2021dec.onnx`):

| Property | Value |
| --- | --- |
| Vector dimension | **128** (verified locally; shape `(1, 128)`) |
| License | **Apache-2.0** |
| Detector | **YuNet** `face_detection_yunet_2023mar.onnx` (MIT) |
| Runtime | OpenCV DNN on Windows/Python 3.12, no GPU required |
| Source | <https://github.com/opencv/opencv_zoo> |

Download and verify both files:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.ml.cli download-models
```

Expected SHA-256 values are checked by the CLI:

```text
yunet.onnx  8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4
sface.onnx  0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79
```

The files are written to `backend/model-artifacts/models/` and are ignored by Git. Never
commit model binaries, facial images, embeddings, or generated reports.

If the files are absent, the default `auto` backend falls back to the **synthetic
descriptor**. It is deterministic and useful for tests, notebooks, and pipeline demos. It
is **not** a facial-recognition model, and every metric produced with it must be labelled
as a pipeline demonstration rather than biometric accuracy.

## Configuration

Optional `ML_` variables can live in the ignored `backend\.env` file:

```dotenv
ML_EMBEDDING_BACKEND=auto
ML_DATA_DIR=ml-data
ML_ARTIFACTS_DIR=model-artifacts
ML_VERIFICATION_THRESHOLD=0.363
ML_VERIFICATION_DISTANCE_THRESHOLD=1.128
ML_VERIFICATION_MARGIN=0.05
ML_INCONCLUSIVE_BAND=0.03
ML_RANDOM_SEED=42
ML_MIN_SAMPLES_PER_CLASS=3
ML_MIN_CLASSES=2
ML_TEST_SIZE=0.2
ML_VALIDATION_SIZE=0.2
ML_CV_FOLDS=3
```

The cosine threshold `0.363` and L2 distance threshold `1.128` are starting values from
the OpenCV Zoo demo. Calibrate them on consented validation data before any operational
use.

## Database migration

Phase 2 adds one table, `ml_models`, through Alembic revision `0002_create_ml_models`:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

Expected current revision:

```text
0002_create_ml_models (head)
```

The migration stores metadata only. Artifacts remain on local disk at the path recorded in
the row. Deleting a row does not delete the dataset; use `delete_model` when artifact
removal is also intended.

## End-to-end synthetic demo

These commands create a non-biometric dataset, validate it, extract embeddings, train,
tune, evaluate, and optionally register metadata. Run them from `backend`.

```powershell
Set-Location backend

# 1. Create clearly labeled synthetic colored shapes (not faces).
.\.venv\Scripts\python.exe -m app.ml.cli generate-synthetic `
  --output ml-data/synthetic `
  --subjects 8 --sessions 4 --samples 4 --seed 42

# 2. Validate, write EDA reports, and extract embeddings.
.\.venv\Scripts\python.exe -m app.ml.cli prepare-dataset `
  --dataset ml-data/synthetic `
  --backend synthetic

# 3. Train KNN and write an evaluation report.
.\.venv\Scripts\python.exe -m app.ml.cli train `
  --dataset ml-data/synthetic `
  --backend synthetic `
  --algorithm knn `
  --name examora-knn

# 4. Run session-aware GridSearchCV.
.\.venv\Scripts\python.exe -m app.ml.cli tune `
  --dataset ml-data/synthetic `
  --backend synthetic `
  --algorithm knn `
  --name examora-knn `
  --max-candidates 12

# 5. Evaluate a stored artifact by path.
.\.venv\Scripts\python.exe -m app.ml.cli evaluate `
  --dataset ml-data/synthetic `
  --backend synthetic `
  --model model-artifacts/models/<artifact>.joblib

# 6. Show readiness and registered models.
.\.venv\Scripts\python.exe -m app.ml.cli status
```

Add `--register` to `train` or `tune` to insert a row into PostgreSQL:

```powershell
.\.venv\Scripts\python.exe -m app.ml.cli train `
  --dataset ml-data/synthetic `
  --backend synthetic `
  --algorithm knn `
  --name examora-knn `
  --register
```

Compare all four algorithms on one shared split:

```powershell
.\.venv\Scripts\python.exe -m app.ml.cli train `
  --dataset ml-data/synthetic `
  --backend synthetic `
  --algorithms knn,svm,random_forest,logistic_regression
```

## API endpoints

All endpoints are under `/api/v1/ml` and require an authenticated administrator. They read
stored metadata; they never start training or load an artifact for public inference.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/ml/status` | Phase, embedding backend, dataset readiness, artifact counts, algorithms, thresholds, warnings |
| GET | `/api/v1/ml/models` | Registered model summaries, newest first |
| GET | `/api/v1/ml/models/{model_id}` | Full metadata for one model |
| GET | `/api/v1/ml/models/{model_id}/evaluation` | Stored measured evaluation or HTTP 404 |

Authentication, CSRF, and role checks reuse the Phase 1 dependencies. A student receives
HTTP 403, and an unauthenticated request receives HTTP 401.

Phase 3 will call `app/services/ml_inference.py` internally. No public facial
identification or verification route exists.

## Frontend workspace

Start the API and frontend from separate PowerShell windows:

```powershell
# Window 1
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8001

# Window 2 (project root)
Set-Location frontend
npm run dev -- --port 3001
```

Sign in as an administrator and open `http://localhost:3001/admin/ml`.

The page shows:

- dataset availability, subjects, sessions, and warnings;
- embedding backend, dimension, license, and whether real model files exist;
- verification thresholds with a calibration warning;
- registered models with version, algorithm, status, and evaluation availability;
- selected model hyperparameters, provenance, and measured metrics;
- per-subject test metrics, FAR/FRR, ROC-AUC, latency, and fit diagnosis;
- the algorithm catalog and the primary KNN designation.

Metrics come from stored reports. If a value is unavailable, the page says so instead of
inventing a number. The workspace uses the Phase 1 monochrome design, light/dark themes,
reusable cards/badges/buttons, and explicit loading, error, and empty states.

## Notebooks

The eight notebooks live in `backend/notebooks/`. Every notebook is executable and uses
synthetic non-biometric data.

| Notebook | Topic |
| --- | --- |
| `01_numpy_pandas.ipynb` | Arrays, DataFrames, embedding shape and similarity |
| `02_dataset_analysis.ipynb` | Manifest analysis, consent, duplicates, class/session balance |
| `03_image_preprocessing.ipynb` | BGR/RGB, resize, normalization, quality checks |
| `04_feature_extraction.ipynb` | Backend status, 128-D embeddings, save/reload |
| `05_knn_classification.ipynb` | Session split, KNN, `k`, scaling, probabilities |
| `06_model_comparison.ipynb` | KNN vs SVM vs Random Forest vs Logistic Regression |
| `07_hyperparameter_tuning.ipynb` | GridSearchCV, macro-F1, leakage prevention |
| `08_model_evaluation.ipynb` | Metrics, confusion matrix, FAR/FRR, verification |

Run Jupyter from `backend`:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m jupyter lab notebooks
```

The notebooks are intentionally committed without stored biometric outputs. Generated
datasets and `.npz` embedding files land in ignored directories.

## Tests and quality checks

Backend:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check app tests
```

Frontend:

```powershell
Set-Location frontend
npm test
npm run lint
npm run typecheck
npm run build
```

Backend tests use an isolated in-memory SQLite database and the synthetic embedding
backend. They do not contact Neon or require downloaded ONNX files.

## Measured synthetic results

The following values were measured locally on the generated 54-image synthetic dataset.
They demonstrate that the pipeline works; they are **not** biometric accuracy results.

| Item | Result |
| --- | --- |
| Validated samples | 54 |
| Embedding backend | Synthetic descriptor, 128-D |
| Best KNN grid result | `n_neighbors=1`, `weights=uniform`, `metric=euclidean` |
| Best cross-validation macro F1 | `0.722222` |
| Held-out test accuracy | `1.0` |
| FAR (macro) | `0.0` |
| Single-probe inference latency | `4.585... ms` |

### Practical four-model comparison

All four algorithms were trained on the same 54-sample synthetic set, the same
session-separated split, and the same 128-D synthetic embeddings. Every model was
registered in PostgreSQL with its measured evaluation.

| Algorithm | CV accuracy | CV macro F1 | Test accuracy | Test macro F1 | Single-probe ms |
| --- | --- | --- | --- | --- | --- |
| KNN (tuned, `k=1`) | `0.8056` | `0.7222` | `1.0` | `0.5` | `8.99` |
| SVM | `0.8056` | `0.7222` | `1.0` | `0.5` | `0.58` |
| Random Forest | `0.8056` | `0.7222` | `1.0` | `0.5` | `47.93` |
| Logistic Regression | `0.8056` | `0.7222` | `1.0` | `0.5` | `0.38` |

The identical scores are expected: synthetic clusters are nearly linearly separable,
so every classifier separates them. They do **not** show that the algorithms are
equivalent on real face embeddings. Test macro F1 is `0.5` because the held-out test
sessions contain only three of the six subjects; accuracy alone hides that gap.
Latency values are single-machine measurements with run-to-run variation. KNN remains
the primary Phase 2 classifier because it is transparent, auditable, and easy to
explain, not because it wins this synthetic tie.

Real evaluation is blocked until consented facial samples are available. Do not copy these
numbers into a report that claims biometric performance.

## Known limitations and warnings

- **No consented facial dataset is available.** Real SFace evaluation remains pending.
- Synthetic clusters are trivially separable, so synthetic scores are high by design.
- Scikit-learn 1.9 emits a `FutureWarning` for `SVC(probability=True)`. The warning is
  known; replacing it with `CalibratedClassifierCV` is a future change.
- This OpenCV build lacks `cv2.CascadeClassifier`. Examora supports YuNet for real face
  checks and raises a clear `FaceDetectorError` rather than silently skipping validation.
- Verification thresholds are starting values, not calibrated production policy.
- No automatic accusation, penalty, or disciplinary action is implemented in any phase.

## Privacy and security rules

1. Only consented samples are accepted. The validator rejects the whole dataset when
   consent is missing.
2. Facial images, embeddings, datasets, and artifacts are never committed. They live under
   ignored `backend/ml-data` and `backend/model-artifacts`.
3. Joblib artifacts are loaded only from the trusted artifact root after a SHA-256 check.
4. ML metadata endpoints are administrator-only. There is no public identification route.
5. The internal inference service refuses synthetic descriptors for verification or
   identification unless a caller explicitly opts into a labeled demonstration with
   `allow_synthetic=True`.
6. Deleting a model row or artifact does not silently retain biometric data elsewhere;
   follow the retention procedure in [DATASET_GUIDE.md](DATASET_GUIDE.md).
7. A verification result supports human review. It is not proof of misconduct.

## Phase 2 checklist

- [x] NumPy, Pandas, Scikit-learn, OpenCV, Pillow, Matplotlib, Seaborn, Joblib, Jupyter,
      IPykernel installed in the existing environment; pinned `requirements-ml.txt`.
- [x] Real embedding model selected, licensed, installed locally, and dimension verified.
- [x] Synthetic descriptor clearly labeled and isolated.
- [x] Dataset validation, consent, duplicates, quality checks, and EDA.
- [x] Session-separated splitting and leakage prevention.
- [x] KNN primary classifier plus SVM, Random Forest, and Logistic Regression.
- [x] Cross-validation, GridSearchCV, over/underfitting analysis.
- [x] Accuracy, precision, recall, F1, confusion matrix, FAR, FRR, ROC-AUC, latency.
- [x] Claimed-identity verification with unknown and inconclusive outcomes.
- [x] Joblib serialization, SHA-256, versioning, metadata, PostgreSQL storage, migration.
- [x] Admin-only ML endpoints and internal inference service.
- [x] Protected `/admin/ml` frontend workspace.
- [x] Eight executable notebooks.
- [x] Tests for the full ML surface.
- [x] Backend Pytest, Ruff, frontend Vitest, ESLint, TypeScript, and production build.
- [x] Documentation: Phase 2, fundamentals, pipeline, evaluation, dataset guide.
- [ ] Real biometric evaluation on consented facial data.
- [ ] Threshold calibration on real validation data.
- [ ] Phase 3 live capture integration (explicitly out of scope).

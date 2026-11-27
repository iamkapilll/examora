# Phase 2 ML pipeline

This document follows one sample from a consented image to a registered model and an
inference result. It names the exact modules and functions involved.

## Pipeline at a glance

```text
manifest + images
   │
   ├─ discover_dataset / read_manifest              app/ml/dataset.py
   ├─ validate_dataset                              app/ml/dataset.py
   ├─ write_eda_report                              app/ml/analysis.py
   │
   ├─ read_image / assess_quality / resize_image    app/ml/preprocessing.py
   ├─ get_embedding_extractor                       app/ml/embeddings.py
   ├─ extract_embeddings                            app/ml/embeddings.py
   │
   ├─ FeatureSet.from_batch                         app/ml/train.py
   ├─ split_feature_set                             app/ml/train.py
   │
   ├─ build_pipeline / train_model                  app/ml/train.py
   ├─ tune_and_evaluate                             app/ml/tune.py
   ├─ evaluate_trained_model                        app/ml/evaluate.py
   │
   ├─ save_and_register                             app/ml/model_registry.py
   └─ load_registered_model / PredictionService     app/ml/model_registry.py,
                                                    app/services/ml_inference.py
```

## Stage 1 — Dataset discovery

**Function:** `discover_dataset(dataset_root)` in `app/ml/dataset.py`

Inputs:

- a directory containing `manifest.csv`, `manifest.jsonl`, or `manifest.json`; or
- a folder tree `subject/session/image` with a root `consent.json`.

Outputs:

- a list of `SampleRecord` objects;
- load warnings (for example, a missing manifest or default session).

Each `SampleRecord` carries `sample_id`, `subject_id`, `session_id`, `image_path`,
`consent_granted`, `captured_at`, `source`, and `relative_path`.

**Consent rule:** without a truthy consent value, the sample is rejected. Folder scanning
requires `consent.json`; it does not assume consent because an image exists.

## Stage 2 — Validation

**Function:** `validate_dataset(records, ...)` in `app/ml/dataset.py`

Checks:

- duplicate sample IDs;
- missing consent;
- missing image files;
- images that OpenCV cannot decode;
- duplicate image content (SHA-256 groups);
- minimum subjects (`min_classes`);
- minimum samples per subject (`min_samples_per_class`);
- number of capture sessions;
- optional quality warnings.

The result is a `DatasetValidationReport` with `is_usable`, counts, errors, and warnings.
A dataset with any error is not usable. The CLI prints these errors and stops before
training.

## Stage 3 — EDA

**Function:** `write_eda_report(records, output_dir, include_images=True)` in
`app/ml/analysis.py`

Produces:

- class and session count tables;
- image dimensions and quality summaries;
- optional sample-image contact sheets;
- JSON/CSV/PNG outputs under `model-artifacts/reports/eda/`.

EDA output is derived from the actual dataset. It never invents missing values.

## Stage 4 — Preprocessing

**Functions:** `read_image`, `to_rgb`, `resize_image`, `normalize_image`, `assess_quality`
in `app/ml/preprocessing.py`

The contract is a BGR `uint8` NumPy array:

| Function | Purpose |
| --- | --- |
| `read_image` | Decode a local file reliably, including non-ASCII Windows paths |
| `to_rgb` / `to_bgr` | Convert channel order for display or model input |
| `resize_image` | Resize to `(width, height)` |
| `normalize_image` | Convert to `float32`, scale, and apply channel normalization |
| `assess_quality` | Blur, brightness, and contrast gate with reasons |
| `validate_single_face` | YuNet-based face count check |

Quality failures are recorded in `EmbeddingBatch.skipped` instead of aborting the entire
run. The caller decides whether enough samples remain.

## Stage 5 — Embeddings

**Functions:** `get_embedding_extractor`, `extract_embeddings`, `save_embedding_batch`,
`load_embedding_batch` in `app/ml/embeddings.py`

Backends:

| Backend | Use | Dimension | License |
| --- | --- | --- | --- |
| `sface` | Real facial embeddings | 128 | Apache-2.0 |
| `synthetic` | Tests, notebooks, demos only | 128 by default | Test/demo only |

`auto` selects SFace when both ONNX files exist; otherwise it selects the synthetic
descriptor and adds a warning.

Output: an `EmbeddingBatch` with:

- `vectors` — `(samples, dimensions)`;
- `labels` — subject IDs;
- `groups` — capture-session IDs;
- `sample_ids`;
- `info` — model name, version, dimension, license, backend;
- `skipped` — samples rejected by quality or face checks.

Embeddings are biometric-adjacent. Save them only under the ignored artifact directory and
delete them when consent is withdrawn.

## Stage 6 — Feature set and session split

**Functions:** `FeatureSet`, `split_feature_set` in `app/ml/train.py`

`FeatureSet` validates matrix shape and row alignment. `split_feature_set`:

1. Requires at least three capture sessions.
2. Uses `GroupShuffleSplit` to isolate test sessions.
3. Uses a second `GroupShuffleSplit` to isolate validation sessions.
4. Confirms every subject appears in training.
5. Confirms each subject has at least `min_samples_per_class` training embeddings.
6. Returns a `FeatureSplit` with indices and session lists.

No individual row is split randomly. This is the leakage-prevention boundary.

## Stage 7 — Training

**Functions:** `build_pipeline`, `build_estimator`, `train_model`, `train_and_evaluate` in
`app/ml/train.py`

Every estimator is wrapped in a Scikit-learn `Pipeline`:

```text
StandardScaler → KNeighborsClassifier
StandardScaler → SVC
StandardScaler → RandomForestClassifier
StandardScaler → LogisticRegression
```

`train_and_evaluate` performs one complete run:

1. split by session;
2. fit on the training partition;
3. measure train, validation, and test accuracy/F1;
4. run session-aware cross-validation on training data;
5. produce an over/underfitting diagnosis;
6. attach notes, including the synthetic-data warning when applicable.

Training time is measured with `time.perf_counter()`.

## Stage 8 — Hyperparameter tuning

**Function:** `tune_and_evaluate` in `app/ml/tune.py`

1. Create the same session-separated split.
2. Select a small algorithm-specific grid.
3. Trim the grid to `max_candidates`.
4. Use `StratifiedGroupKFold` on training sessions (fallback `GroupKFold`).
5. Optimize **macro F1**.
6. Score validation and test once with the best configuration.

The test sessions never enter `GridSearchCV`. `best_cv_score` is a cross-validation score,
not a test score; the report keeps them separate.

## Stage 9 — Evaluation

**Function:** `evaluate_trained_model` in `app/ml/evaluate.py`

Produces an `EvaluationReport` with:

- train/validation/test classification metrics;
- per-subject precision, recall, F1, support;
- confusion matrices (counts and normalized);
- one-vs-rest FAR/FRR for validation and test;
- ROC-AUC when valid;
- single-probe and batch latency;
- overfitting diagnosis;
- split and session provenance;
- notes and optional plot paths.

`write_evaluation_report` persists `evaluation.json`, `per_class_metrics.csv`,
`confusion_matrix.png`, `per_class_metrics.png`, and ROC curves when available.

See [MODEL_EVALUATION.md](MODEL_EVALUATION.md) for definitions.

## Stage 10 — Verification

**Functions:** `templates_from_batch`, `verify_claimed_identity`, `identify_probe`,
`calibrate_threshold` in `app/ml/verification.py`

Verification flow:

1. Build one enrollment template per subject (all enrolled vectors plus a centroid).
2. Score the probe against every template.
3. Compare the claimed score with the threshold.
4. Compare the claimed score with the best alternative and the required margin.
5. Return `verified`, `rejected`, `inconclusive`, or `unknown_identity` with reasons.

Identification flow:

1. Score the probe against every template.
2. Choose the best subject.
3. Reject when the best score fails the threshold or the margin.
4. Return `identified`, `unknown_identity`, or `inconclusive`.

Neither function makes an accusation or assigns a penalty.

## Stage 11 — Artifact persistence

**Functions:** `save_model_artifact`, `load_model_artifact` in `app/ml/predict.py`;
`save_and_register`, `load_registered_model` in `app/ml/model_registry.py`

Artifacts:

- are written with Joblib under `backend/model-artifacts/models/`;
- have a sidecar JSON metadata file;
- are hashed with SHA-256;
- store algorithm, classes, feature dimension, embedding provenance, dataset version,
  hyperparameters, training metadata, evaluation, notes, and creation time;
- are loaded only from the trusted artifact root, and only after hash verification.

The database row stores the relative path, hash, size, algorithm, status, embedding
metadata, dataset version, sample count, feature dimension, metrics, evaluation, training
metadata, and notes.

## Stage 12 — Internal inference

**Service:** `app/services/ml_inference.py`

The service is for Phase 3. It:

- loads a registered model through the trusted loader;
- validates the embedding dimension;
- returns predictions with ranked alternatives;
- refuses synthetic descriptors for verification or identification unless the caller
  explicitly passes `allow_synthetic=True` for a labeled demonstration;
- keeps facial identification off public routes;
- is covered by tests without exposing a public endpoint.

## Stage 13 — Admin metadata API

**Routes:** `app/api/routes/ml.py`

| Endpoint | Reads |
| --- | --- |
| `GET /api/v1/ml/status` | Settings, backend status, cheap dataset status, artifact counts, algorithm catalog |
| `GET /api/v1/ml/models` | Registered model rows |
| `GET /api/v1/ml/models/{id}` | One model row |
| `GET /api/v1/ml/models/{id}/evaluation` | Stored evaluation JSON |

These endpoints never train, never load a model artifact for inference, and never expose
facial templates. They reuse Phase 1 authentication, CSRF, and administrator role checks.

## Stage 14 — Frontend

**Page:** `frontend/src/app/admin/ml/page.tsx`

The page loads `/api/v1/ml/status` and `/api/v1/ml/models`, then loads the selected model
and its evaluation. It renders:

- dataset readiness and warnings;
- embedding backend and license;
- thresholds with a calibration warning;
- model list with version, algorithm, status, and evaluation availability;
- hyperparameters and provenance;
- measured metrics, per-subject table, FAR/FRR, ROC-AUC, latency, and fit diagnosis;
- algorithm catalog.

Unavailable metrics are labelled as unavailable. Empty and error states are explicit.

## Data-flow summary

| Stage | Main input | Main output | Persisted? |
| --- | --- | --- | --- |
| Discovery | Directory/manifest | `SampleRecord` list | No |
| Validation | Records | `DatasetValidationReport` | JSON report |
| EDA | Records | Tables and plots | `model-artifacts/reports/eda` |
| Preprocessing | Image file | BGR array / quality report | No |
| Embedding | BGR array | Vector | Optional `.npz`, ignored |
| Split | `FeatureSet` | `FeatureSplit` | In metadata |
| Training | Train vectors | `TrainedModel` | Joblib artifact |
| Tuning | Train vectors | `TuningResult` | Artifact + metadata |
| Evaluation | Fitted model + split | `EvaluationReport` | JSON/CSV/PNG |
| Registry | Result | `MLModel` row + artifact | PostgreSQL + disk |
| API | Model rows | JSON metadata | No |
| Inference | Registered model + vector | Prediction | No public route |

## Failure behavior

| Problem | Behavior |
| --- | --- |
| Missing manifest | `ManifestError` / dataset error with a clear message |
| Missing consent | Validation error; dataset unusable |
| Unreadable image | Recorded in `unreadable_files`; validation error |
| Duplicate image | Recorded in `duplicate_files`; validation error |
| Too few sessions | `InsufficientDataError` with guidance |
| Subject missing from training | `InsufficientDataError`; no silent drop |
| Missing ONNX files with `sface` | `EmbeddingModelUnavailable` with download guidance |
| No face / multiple faces | Skip reason or `NoFaceDetected` / `MultipleFacesDetected` |
| Dimension mismatch | `ValueError` before prediction |
| Artifact outside trusted root | `UntrustedArtifactError` |
| Hash mismatch | `ArtifactIntegrityError` |
| ROC-AUC not computable | `available: false` with a reason |
| No stored evaluation | HTTP 404, not a fabricated report |

## Exact commands

Run from `backend`:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.ml.cli status
.\.venv\Scripts\python.exe -m app.ml.cli generate-synthetic --output ml-data/synthetic
.\.venv\Scripts\python.exe -m app.ml.cli prepare-dataset --dataset ml-data/synthetic --backend synthetic
.\.venv\Scripts\python.exe -m app.ml.cli train --dataset ml-data/synthetic --backend synthetic --algorithm knn --register
.\.venv\Scripts\python.exe -m app.ml.cli tune --dataset ml-data/synthetic --backend synthetic --algorithm knn --register
.\.venv\Scripts\python.exe -m app.ml.cli evaluate --dataset ml-data/synthetic --backend synthetic --model model-artifacts/models/<artifact>.joblib
```

Run the tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check app tests
```

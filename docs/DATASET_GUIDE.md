# Dataset guide

Phase 2 accepts only **consented** samples. Facial images, embeddings, manifests, and
generated reports are sensitive local artifacts. They must stay under ignored directories
and must never be committed to Git.

## 1. Directory layout

A manifest-based dataset:

```text
backend/ml-data/
  my-consented-dataset/
    manifest.csv
    consent.json                # optional for manifest datasets
    images/
      subject-001/
        session-001/
          frame-001.jpg
          frame-002.jpg
        session-002/
          frame-001.jpg
      subject-002/
        session-001/
          frame-001.jpg
```

A folder-scan dataset without a manifest:

```text
backend/ml-data/
  my-consented-dataset/
    consent.json
    subject-001/
      session-001/
        frame-001.jpg
      session-002/
        frame-001.jpg
    subject-002/
      session-001/
        frame-001.jpg
```

Both are ignored by Git through `ml-data/` in the root `.gitignore`.

## 2. Manifest columns

Required columns:

| Column | Meaning | Example |
| --- | --- | --- |
| `sample_id` | Unique sample identifier | `subject-001__s01__f01` |
| `subject_id` | Enrolled subject | `subject-001` |
| `session_id` | Capture session, not a frame | `subject-001__session-01` |
| `image_path` | Relative path from the dataset root | `images/subject-001/session-01/frame-01.jpg` |
| `consent_granted` | Truthy consent flag | `true` |

Optional columns:

| Column | Meaning |
| --- | --- |
| `captured_at` | ISO-8601 capture time |
| `source` | `webcam`, `upload`, `synthetic`, etc. |

Accepted truthy consent values: `1`, `true`, `yes`, `y`, `granted` (case-insensitive).

Example CSV:

```csv
sample_id,subject_id,session_id,image_path,consent_granted,captured_at,source
subject-001__s01__f01,subject-001,subject-001__session-01,images/subject-001/session-01/frame-01.jpg,true,2026-01-10T09:00:00Z,upload
subject-001__s01__f02,subject-001,subject-001__session-01,images/subject-001/session-01/frame-02.jpg,true,2026-01-10T09:00:05Z,upload
```

## 3. Consent rules

1. A sample without recorded consent is rejected.
2. A dataset with any consent violation is **not usable**.
3. Folder scanning without `consent.json` marks every sample as lacking consent.
4. Consent must be specific to the collection and processing purpose.
5. Withdrawing consent must lead to deletion of the images, embeddings, and any derived
   artifacts that can identify the person.

Example `consent.json` for folder scanning:

```json
{
  "consent_granted": true,
  "captured_at": "2026-01-10T09:00:00Z",
  "source": "consented-upload"
}
```

This file is a convenience for local fixtures. A real deployment should record consent per
subject with an auditable reference, not a single folder-wide boolean.

## 4. Capture sessions

A **session** is one recording or one sitting. Multiple frames from the same session are
near-duplicates. If they are split across training and test, the model can memorise the
session and appear more accurate than it is.

Rules:

- Use at least **three sessions per subject** where possible.
- Never reuse a `session_id` across subjects.
- Split by session, never by random row.
- A subject with only one session produces a validation warning and may make a safe split
  impossible.

`split_feature_set` and `split_by_session` raise `InsufficientDataError` with guidance when
the data is too small. They do not silently drop a subject.

## 5. Minimum data

Defaults in `app/ml/config.py`:

| Setting | Default | Meaning |
| --- | --- | --- |
| `ML_MIN_CLASSES` | `2` | At least two subjects |
| `ML_MIN_SAMPLES_PER_CLASS` | `3` | At least three training embeddings per subject |
| `ML_TEST_SIZE` | `0.2` | Test share of sessions |
| `ML_VALIDATION_SIZE` | `0.2` | Validation share of sessions |
| `ML_CV_FOLDS` | `3` | Maximum cross-validation folds |

These are engineering minimums for a pipeline demo, not statistical recommendations. Real
face-recognition evaluation needs many more subjects, sessions, and demographic coverage.

## 6. Image requirements

- Formats: JPG, JPEG, PNG, WebP, BMP.
- Decodable by OpenCV.
- Three channels (or convertible grayscale/RGBA).
- Reasonable exposure and contrast.
- Acceptable blur score.
- Exactly one face when face validation is enabled.

Quality defaults:

| Check | Default | Behavior |
| --- | --- | --- |
| Blur (Laplacian variance) | `>= 50` | Below is flagged blurry |
| Brightness (mean gray) | `35–225` | Outside is too dark/bright |
| Contrast (gray std) | `>= 10` | Below is low contrast |

`extract_embeddings` records skipped samples with reasons. The caller can decide whether
the remaining count is sufficient.

## 7. Generating synthetic data

Synthetic data is for tests, notebooks, and pipeline demonstrations only.

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.ml.cli generate-synthetic `
  --output ml-data/synthetic `
  --subjects 8 `
  --sessions 4 `
  --samples 4 `
  --seed 42
```

Output:

- colored shapes with the word `SYNTHETIC`;
- a `manifest.csv` with consent marked `true`;
- a `README.md` stating it is not biometric data;
- no faces.

Metrics from this dataset demonstrate the code path. They are not biometric accuracy.

## 8. Inspecting a dataset

Cheap status (no image decoding or hashing):

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -c "from app.ml.dataset import inspect_dataset_status; import json; print(json.dumps(inspect_dataset_status('ml-data/synthetic'), indent=2))"
```

Full validation and EDA:

```powershell
.\.venv\Scripts\python.exe -m app.ml.cli prepare-dataset --dataset ml-data/synthetic --backend synthetic
```

From Python:

```python
from app.ml.dataset import load_dataset

records, report = load_dataset(
    "ml-data/synthetic",
    check_images=True,
    check_duplicates=True,
    min_samples_per_class=3,
    min_classes=2,
)
print(report.to_dict())
```

## 9. Common validation errors

| Error | Cause | Fix |
| --- | --- | --- |
| `Manifest is missing required columns` | Missing consent/session/etc. | Add the required columns |
| `Duplicate sample IDs` | Same `sample_id` twice | Make IDs unique |
| `sample(s) lack recorded consent` | Consent false/blank | Record consent or remove the sample |
| `image file(s) are missing` | Bad relative path | Correct the path |
| `image file(s) cannot be decoded` | Corrupt or unsupported file | Replace the file |
| `duplicate image group(s) detected` | Same bytes under two IDs | Remove the duplicate |
| `At least N subjects are required` | Too few classes | Add subjects or lower the threshold for a demo |
| `Subject X has N sample(s); at least M required` | Class too small | Collect more samples |
| `Fewer than three capture sessions` | Warning only | Collect more sessions |
| `These subjects have no training samples` | Session split left a subject out | Add sessions |
| `These subjects have too few training samples` | Split reduced a class below the minimum | Add sessions |

The CLI prints these errors and exits non-zero. It does not train on an unusable dataset.

## 10. Adding real consented data

1. Obtain explicit consent for collection, storage, and model evaluation.
2. Assign a stable pseudonymous `subject_id`; do not use names or emails.
3. Record one `session_id` per capture sitting.
4. Store images under `backend/ml-data/<dataset>/images/...`.
5. Write a manifest with the required columns.
6. Run `prepare-dataset` and read every error and warning.
7. Split by session and inspect split sizes.
8. Train and evaluate.
9. Calibrate verification thresholds on the validation split.
10. Record the dataset version fingerprint and model artifact hash.

Do not upload real facial images to a public repository, issue tracker, or chat. Do not
paste embeddings into a notebook committed to Git.

## 11. Retention and deletion

When consent is withdrawn:

1. Delete the subject's images from the local dataset.
2. Regenerate the manifest without those samples.
3. Delete any saved `.npz` embedding batches that include the subject.
4. Delete affected model artifacts and their metadata rows with `delete_model`.
5. Retrain if the model is still needed.
6. Keep an audit note that deletion occurred, without retaining the biometric data itself.

`delete_model(database, model_id, remove_artifact=True)` removes the metadata row and the
local artifact plus its sidecar metadata. It does not touch the dataset.

## 12. Privacy checklist

- [ ] Every sample has recorded consent.
- [ ] Images and embeddings are under ignored local directories.
- [ ] No names, emails, or raw identifiers in `subject_id`.
- [ ] No biometric data in tests, notebooks, docs, or fixtures.
- [ ] No public identification endpoint.
- [ ] Model artifacts are loaded only from the trusted local root after hash verification.
- [ ] Deletion procedure is documented and tested.
- [ ] Any reported metric states whether the data was synthetic or real.

## 13. Related documents

- [PHASE_2.md](PHASE_2.md) — complete Phase 2 overview and commands.
- [ML_PIPELINE.md](ML_PIPELINE.md) — discovery, validation, embeddings, training.
- [MODEL_EVALUATION.md](MODEL_EVALUATION.md) — metrics and honesty rules.
- [ML_FUNDAMENTALS.md](ML_FUNDAMENTALS.md) — beginner-friendly concepts.

# Machine-learning fundamentals

This guide explains the ideas behind Phase 2 in beginner-friendly language. It is not a
mathematics textbook. Each concept is tied to a concrete file or function in
`backend/app/ml/`.

## 1. What machine learning is doing here

Traditional code follows rules written by a person:

```python
if image_is_blurry:
    reject(image)
```

A supervised classifier instead learns a relationship from examples:

```text
(input example, correct answer) pairs → model → prediction for a new example
```

In Examora Phase 2:

- the **input** is a numeric **embedding** extracted from one image;
- the **label** is the subject (student) identifier;
- the **model** learns to map embeddings to subject labels;
- the **prediction** is a candidate subject, used only as a signal for later human
  review.

Phase 2 does not collect live webcam frames. It trains and evaluates on consented or
clearly labeled synthetic data.

## 2. Features, labels, and samples

| Term | Meaning | Examora example |
| --- | --- | --- |
| Sample | One observation | One consented image |
| Feature | A measurable input value | One dimension of an embedding |
| Feature vector | All features for one sample | A 128-number array |
| Label / class | The correct answer | `subject-07` |
| Group | A unit that must not leak across splits | Capture session `subject-07__session-02` |
| Dataset | Samples plus labels and provenance | Manifest CSV plus images |

A feature matrix has shape `(samples, features)`. In `app/ml/train.py`, `FeatureSet`
enforces that labels, groups, and sample IDs have the same number of rows as the matrix.

## 3. Why embeddings instead of raw pixels

A 96×96 colour image has 27,648 pixel values. Most of them describe lighting, background,
and compression noise, not identity. An **embedding model** compresses an image into a
short vector where similar faces are close together.

Phase 2 uses:

- **SFace** — a real 128-dimensional ONNX model from OpenCV Zoo (Apache-2.0), paired with
  the YuNet detector (MIT).
- **Synthetic descriptor** — a deterministic image-statistics vector for tests and
  notebooks. It is **not** a face-recognition model.

The smaller vector makes training fast and makes distance calculations meaningful. The
trade-off is that the embedding model's quality limits everything downstream. A classifier
cannot recover identity information the embedding never captured.

## 4. Distance and similarity

Two embeddings can be compared in several ways.

### Euclidean distance

```text
d(a, b) = sqrt(sum((a_i - b_i)^2))
```

- Lower means more similar.
- Sensitive to vector magnitude, so Examora standardizes features before distance-based
  classifiers.

### Cosine similarity

```text
cos(a, b) = (a · b) / (||a|| ||b||)
```

- Ranges from `-1` to `1`.
- Higher means more similar.
- Ignores magnitude, so it focuses on direction.

### Why the direction matters

A verification threshold must match the metric:

- cosine: accept when `score >= threshold` (SFace starting value `0.363`);
- Euclidean: accept when `distance <= threshold` (starting value `1.128`).

Mixing them up silently inverts decisions. `app/ml/verification.py` keeps the metric and
threshold together in every result.

## 5. Preprocessing is part of the model

`app/ml/preprocessing.py` makes the image contract explicit:

1. Read the file as a BGR `uint8` array with `cv2.imdecode` (reliable on Windows paths).
2. Convert to RGB for display and colour analysis.
3. Resize to the size the model expects.
4. Normalize pixels to `float32`.
5. Check blur, brightness, and contrast.
6. Optionally require exactly one detected face.

Skipping quality checks does not make a model more robust; it feeds garbage into the
embedding step and produces confident nonsense. `assess_quality` returns reasons so the
pipeline can skip a sample and record why.

## 6. K-Nearest Neighbours (primary classifier)

KNN stores the training embeddings. To classify a new embedding:

1. Compute its distance to every training embedding.
2. Take the `k` closest neighbours.
3. Vote by label, optionally weighting closer neighbours more.

```text
probe → nearest neighbours: subject-A, subject-A, subject-B
k = 3 → majority vote → subject-A
```

**Advantages**

- Easy to explain and audit.
- No real training phase; new consented samples can be added.
- Works well when same-subject embeddings form tight clusters.

**Limitations**

- Prediction cost grows with the number of stored samples.
- Sensitive to feature scaling and irrelevant dimensions.
- A large class can dominate a plain majority vote.
- A neighbour vote is not a calibrated probability of identity.

Examora uses KNN as the primary Phase 2 classifier because transparency matters more than
a small accuracy gain on a tiny dataset.

## 7. Support Vector Machine (SVM)

An SVM finds a boundary that separates classes with the widest possible margin. The RBF
kernel lets the boundary curve around non-linear clusters.

- Good for high-dimensional data and clear margins.
- Less interpretable than KNN.
- Requires scaling and tuning of `C` and `gamma`.
- Probability estimates need an internal calibration step. Scikit-learn 1.9 deprecates
  `SVC(probability=True)`; the known warning is documented rather than hidden.

## 8. Random Forest

A Random Forest trains many decision trees on random subsets of data and features, then
votes.

- Handles non-linear boundaries and noisy dimensions.
- Provides feature-importance diagnostics.
- Works without extensive scaling.
- Large ensembles are slower and can overfit small datasets without depth limits.
- Probabilities are often overconfident.

## 9. Logistic Regression

Logistic Regression is a linear probabilistic baseline. It estimates a weighted sum of
features and turns it into class probabilities.

- Fast and interpretable.
- Useful for checking whether classes are approximately linearly separable.
- May underfit complex face-embedding clusters.
- Sensitive to scaling.

If Logistic Regression performs almost as well as KNN, the classes may be nearly linearly
separable. If it performs much worse, a non-linear model may be justified.

## 10. Training, validation, and test splits

| Split | Purpose | Rule |
| --- | --- | --- |
| Training | Fit the model | The only data the model sees during fitting |
| Validation | Compare configurations and diagnose fit | Never used to update weights |
| Test | Final honest estimate | Scored once, after all choices are made |

A common mistake is tuning on the test set. After many choices, the test score becomes an
optimistic best-of-many number rather than an unbiased estimate.

Examora separates **capture sessions**, not individual rows. Frames from one recording are
highly similar. Random row splitting would put near-duplicates in both training and test,
inflating the score. `split_feature_set` uses `GroupShuffleSplit` on session IDs and refuses
to continue if a subject has no training session.

## 11. Cross-validation

Cross-validation repeats training and validation across several folds:

```text
fold 1: validate on part 1, train on parts 2–k
fold 2: validate on part 2, train on parts 1, 3–k
...
```

Examora uses `StratifiedGroupKFold` where possible, falling back to `GroupKFold`. Groups
are capture sessions, so a session never appears in both sides of a fold. The mean and
standard deviation of fold scores show stability, not just one lucky split.

## 12. Overfitting and underfitting

| Symptom | Meaning | Typical response |
| --- | --- | --- |
| High training score, low validation score | Overfitting | Simplify the model, regularize, collect more sessions |
| Low training and validation scores | Underfitting | Use a stronger model or better features |
| Training and validation close, both reasonable | Reasonable fit | Keep evaluating on test and real data |

`overfitting_analysis` in `app/ml/train.py` reports the gap and a plain-language status. It
does not hide small datasets behind a single accuracy number.

## 13. Identification versus verification

These are different questions:

| Task | Question | Output |
| --- | --- | --- |
| Identification | "Who is this?" | Best matching enrolled subject or `unknown_identity` |
| Verification | "Is this the person who claims this identity?" | `verified`, `rejected`, `inconclusive`, or `unknown_identity` |

Verification compares a probe with the claimed subject and with the closest alternative. A
borderline score, or a close alternative identity, produces `inconclusive`. A claim with no
enrollment template produces `unknown_identity`.

`app/ml/verification.py` never returns "cheating". It returns evidence status plus reasons.
Any future operational use must support human review.

## 14. FAR, FRR, EER, and ROC-AUC

For verification:

- **Genuine attempt** — the probe really is the claimed person.
- **Impostor attempt** — the probe is someone else.

| Metric | Definition | Intuition |
| --- | --- | --- |
| FAR | False acceptance rate | Share of impostors wrongly accepted |
| FRR | False rejection rate | Share of genuine users wrongly rejected |
| TAR | True acceptance rate | `1 - FRR` |
| EER | Equal error rate | Threshold where FAR and FRR are closest |
| ROC-AUC | Area under the ROC curve | Ranking quality across thresholds |

Lower FAR and FRR are better. Moving a threshold trades one for the other. A high
threshold usually lowers FAR and raises FRR. The right balance depends on the operational
cost of each error and must be calibrated on real consented validation data.

For multiclass identification, Examora also reports one-vs-rest FAR and FRR: each subject
is treated as the positive class and everyone else as an impostor.

ROC-AUC is only reported when the split contains the required classes and both score types.
If it cannot be computed, the report includes a reason. It never substitutes a guessed
value.

## 15. Class imbalance

If one subject has 500 samples and another has 5, a lazy model can predict the large class
often and still look accurate. Examora:

- reports per-subject precision, recall, F1, and support;
- reports macro averages that weight every subject equally;
- uses `class_weight="balanced"` for SVM, Random Forest, and Logistic Regression;
- selects tuning configurations by macro F1, not plain accuracy.

Accuracy alone is not enough for identity systems.

## 16. Reproducibility

Reproducibility means another person can obtain the same result from the same inputs.
Phase 2 records:

- random seed;
- dataset version fingerprint;
- embedding backend, model name, dimension, and license;
- algorithm and hyperparameters;
- split sizes and session IDs;
- training duration;
- measured metrics and evaluation timestamp;
- artifact SHA-256.

`StandardScaler` + estimator pipelines are stored as one object, so preprocessing cannot
drift between training and inference.

## 17. What Phase 2 deliberately does not do

- No live webcam capture or monitoring.
- No examination scheduling or management.
- No LLMs, RAG, LangChain, or LangGraph.
- No automatic accusations, penalties, or disciplinary actions.
- No public facial identification endpoint.
- No claim that synthetic metrics are biometric accuracy.

Phase 3 may connect capture infrastructure to the internal inference service, but that is
outside this phase and requires explicit approval.

## 18. Where to go next

- [ML_PIPELINE.md](ML_PIPELINE.md) — the exact code path from image to registered model.
- [MODEL_EVALUATION.md](MODEL_EVALUATION.md) — how to read every reported metric.
- [DATASET_GUIDE.md](DATASET_GUIDE.md) — manifest rules, consent, and retention.
- `backend/notebooks/` — runnable examples for each concept.

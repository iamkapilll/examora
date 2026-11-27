# Model evaluation guide

Phase 2 reports only measured values. If a metric cannot be computed, the report explains
why and leaves the value unavailable. This guide explains what each number means and how to
avoid misreading it.

## 1. The evaluation split is not negotiable

`evaluate_trained_model` uses the same session-separated split as training:

- **Training sessions** fit the model.
- **Validation sessions** compare configurations and diagnose fit.
- **Test sessions** are scored once, after all choices are made.

The test partition is created before any fitting. It never enters `GridSearchCV`, never
updates the scaler, and never selects hyperparameters. This is what makes the test number
an honest generalisation estimate rather than a best-of-many artefact.

## 2. Classification metrics

For each split, `classification_metrics` reports:

| Metric | Definition | What it answers |
| --- | --- | --- |
| Accuracy | Correct predictions / all predictions | Overall hit rate |
| Precision (per class) | TP / (TP + FP) | When the model says this subject, how often is it right? |
| Recall (per class) | TP / (TP + FN) | Of this subject's samples, how many were found? |
| F1 (per class) | Harmonic mean of precision and recall | Balance between the two |
| Macro average | Mean of per-class scores | Every subject weighted equally |
| Weighted average | Mean weighted by support | Large classes dominate |
| Support | Number of true samples for a class | How much evidence the metric has |

In identity systems, **macro** averages matter. A model that ignores a small class can still
have high accuracy, but its macro recall exposes the omission.

## 3. Confusion matrix

The confusion matrix has one row per true subject and one column per predicted subject:

```text
                 predicted A   predicted B   predicted C
true A                8             1             1
true B                0            10             0
true C                2             0             8
```

- The diagonal is correct.
- Off-diagonal cells show which subjects are confused.
- Row-normalized values turn each row into recall per subject.

`confusion_matrix.png` is generated from the measured matrix. It is not a template.

## 4. FAR and FRR

For verification-style scoring:

```text
FAR = impostor attempts accepted / all impostor attempts
FRR = genuine attempts rejected / all genuine attempts
TAR = 1 - FRR
```

For multiclass identification, Examora also computes one-vs-rest error rates: each subject
is treated as the positive class and every other subject as an impostor.

- **FAR** answers: how often is someone else accepted as this subject?
- **FRR** answers: how often is the real subject rejected?

A threshold change trades one for the other. There is no universally correct threshold;
the operational cost of each error decides the balance. Calibrate on real consented
validation data, not on synthetic fixtures.

## 5. ROC-AUC

ROC-AUC measures how well scores rank genuine attempts above impostor attempts across all
thresholds.

- `1.0` is perfect ranking.
- `0.5` is random ranking.
- Below `0.5` means the score direction is inverted.

Examora reports ROC-AUC only when it is mathematically valid:

- the test split contains the required classes;
- both genuine and impostor scores exist;
- the estimator exposes probabilities for multiclass ROC-AUC.

If not, the JSON contains:

```json
{
  "available": false,
  "reason": "ROC-AUC requires every model class in the test split; missing: subject-07"
}
```

The admin page displays "Unavailable" and the reason. It never fills in a placeholder score.

## 6. Equal error rate (EER)

EER is the point where FAR and FRR are closest. It summarises the trade-off in one number,
but it is not a substitute for inspecting both error rates at the chosen operating
threshold.

`compute_eer` returns the threshold, FAR, and FRR at that point. It requires both genuine
and impostor scores.

## 7. Inference latency

`measure_inference_latency` measures:

- **single_probe_ms** — average time for one prediction over a number of repeats;
- **batch_ms** — time to predict the whole test batch;
- **per_sample_ms** — batch time divided by batch size.

Latency is machine-specific. It is useful for spotting regressions on the same machine, not
for promising production response times.

## 8. Overfitting and underfitting

`overfitting_analysis` compares training accuracy with validation accuracy:

| Status | Condition | Interpretation |
| --- | --- | --- |
| `possible_underfitting` | Both scores below `0.6` | Model or features are too weak |
| `possible_overfitting` | Gap above `0.2` and training above `0.8` | Model memorised training sessions |
| `high_generalization_gap` | Gap above `0.1` | Noticeable gap; collect more sessions |
| `reasonable_fit` | Otherwise | Training and validation are close |

The labels are deliberately cautious. They describe a pattern; they are not a verdict.

## 9. Verification evaluation

Verification needs genuine and impostor score pairs:

- **Genuine score** — probe compared with its true subject's template.
- **Impostor score** — probe compared with a different subject's template.

`verification_metrics` returns FAR, FRR, TAR, balanced accuracy, and ROC-AUC at one
threshold. `compute_eer` searches thresholds for the closest FAR/FRR.

The score direction depends on the metric:

- cosine: higher is more genuine; accept when `score >= threshold`;
- Euclidean: lower is more genuine; accept when `distance <= threshold`.

Report the metric with every threshold. A bare number is ambiguous.

## 10. Identification versus verification reports

| Report section | View | Metrics |
| --- | --- | --- |
| `train`, `validation`, `test` | Identification | Accuracy, precision, recall, F1, confusion matrix |
| `error_rates` | One-vs-rest identification | FAR, FRR per subject and macro |
| `roc_auc` | Multiclass identification | Macro one-vs-rest ROC-AUC when valid |
| `verification_metrics` / `compute_eer` | Claimed-identity verification | FAR, FRR, TAR, EER, ROC-AUC |

Mixing these views produces misleading claims. "99% accuracy" from a closed-set
identification test does not mean "99% reliable verification in production".

## 11. Synthetic versus real evaluation

The repository currently has **no consented facial dataset**. Tests, notebooks, and the
end-to-end demo use a synthetic descriptor and synthetic colored shapes.

Therefore:

- synthetic metrics demonstrate that the pipeline runs;
- synthetic clusters are trivially separable, so scores are often near `1.0`;
- synthetic metrics are **not** biometric accuracy;
- the API and UI label the synthetic backend explicitly;
- real evaluation is blocked until consented samples and the SFace/YuNet files are
  available.

Never copy synthetic numbers into a claim about real face recognition.

## 12. What makes a real evaluation trustworthy

1. **Consent** recorded for every sample.
2. **Session-separated** train/validation/test splits.
3. **Enough subjects and sessions** per subject.
4. **Quality filtering** with recorded skip reasons.
5. **Threshold calibration** on validation data, not test data.
6. **Per-subject reporting**, not only aggregate accuracy.
7. **Both error rates** (FAR and FRR) at the chosen operating point.
8. **Artifact provenance**: embedding model, dimension, dataset version, seed, hash.
9. **Human review** for any operational decision.

## 13. Reading the admin page

The `/admin/ml` page shows:

- test accuracy, macro precision, macro recall, and macro F1;
- FAR and FRR (macro);
- ROC-AUC or an explicit unavailable reason;
- single-probe latency;
- session split sizes;
- fit diagnosis and note;
- per-subject precision/recall/F1/support;
- evaluation notes and generation time.

If no evaluation is stored, the page says so. If the evaluation endpoint returns 404, the
page explains that the evaluate CLI command must be run.

## 14. Reproducing an evaluation

From `backend`:

```powershell
Set-Location backend

# Train and store an evaluation with the artifact.
.\.venv\Scripts\python.exe -m app.ml.cli train `
  --dataset ml-data/synthetic `
  --backend synthetic `
  --algorithm knn `
  --name examora-knn

# Or evaluate an existing artifact.
.\.venv\Scripts\python.exe -m app.ml.cli evaluate `
  --dataset ml-data/synthetic `
  --backend synthetic `
  --model model-artifacts/models/<artifact>.joblib
```

The CLI prints JSON and writes plots under `model-artifacts/reports/`. Compare runs only
when the dataset version, embedding backend, split seed, and algorithm are recorded.

## 15. Honesty checklist before publishing a metric

- [ ] Is the dataset real and consented, or clearly labeled synthetic?
- [ ] Was the test split session-separated?
- [ ] Was the test set untouched during tuning?
- [ ] Is the metric appropriate for identification or verification?
- [ ] Are FAR and FRR both reported?
- [ ] Is ROC-AUC marked unavailable when invalid?
- [ ] Is latency labeled machine-specific?
- [ ] Are thresholds labeled calibrated or starting values?
- [ ] Does the claim avoid accusing or penalising a student?

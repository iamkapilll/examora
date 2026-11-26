"""Phase 2 machine-learning engine for Examora AI.

The package is deliberately split into small modules so the pipeline can be
learned, tested, and reviewed in isolation:

* :mod:`app.ml.config` - paths, thresholds, and reproducible defaults.
* :mod:`app.ml.dataset` - manifest loading, validation, and session-aware splits.
* :mod:`app.ml.preprocessing` - OpenCV image quality and face checks.
* :mod:`app.ml.embeddings` - SFace (real) and synthetic (test/demo) descriptors.
* :mod:`app.ml.train` - KNN, SVM, Random Forest, and Logistic Regression.
* :mod:`app.ml.tune` - GridSearchCV hyperparameter tuning.
* :mod:`app.ml.evaluate` - identification and verification metrics.
* :mod:`app.ml.verification` - claimed-identity decisions and unknown rejection.
* :mod:`app.ml.model_registry` - trusted local artifacts plus PostgreSQL metadata.

Phase 2 does not perform live webcam monitoring and does not expose public
facial-identification endpoints. Predictions are decision support only and must
never be used to automatically accuse a student.
"""

__version__ = "2.0.0"

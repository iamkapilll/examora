# Examora AI

Examora AI is an online exam proctoring platform foundation. **Phases 1–3 are implemented
in the application:** secure accounts, role-based access, a PostgreSQL-backed API,
responsive student and administrator workspaces, a consent-based machine-learning engine,
and human-reviewed proctoring observations. Additive migration `0003_create_proctoring`
is applied to the configured Neon database.

> **Scope boundary:** Phase 3 collects sampled webcam and optional derived audio signals
> only after explicit consent. Operational identity verification remains disabled pending
> consented real-data evaluation and threshold calibration. Signals support human review;
> the system does not accuse students, apply penalties, or end examinations.

## What is included

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Psycopg 3, PostgreSQL,
  Alembic, Argon2, and expiring JWTs in HttpOnly cookies.
- **Machine learning:** dataset validation, OpenCV preprocessing, SFace 128-D embeddings
  (Apache-2.0) with YuNet detection (MIT), KNN/SVM/Random Forest/Logistic Regression,
  session-separated evaluation, FAR/FRR/ROC-AUC, claimed-identity verification, Joblib
  artifacts, and PostgreSQL model metadata.
- **Frontend:** Next.js App Router, TypeScript, Tailwind CSS, shadcn/ui, Lucide React,
  Vitest, and responsive student and administrator workspaces, including `/admin/ml`,
  `/proctoring`, and `/admin/proctoring`.
- **Database:** two Alembic migrations are applied to the dedicated Examora Neon database:
  `0001_create_users` and `0002_create_ml_models`. Automated backend tests use an isolated
  in-memory SQLite database. Migration `0003_create_proctoring` is applied to Neon.
- **Teaching and docs:** eight executable notebooks using synthetic non-biometric data and
  five Phase 2 guides.
- **Privacy and security:** public registration is student-only; administrator accounts
  are created through an interactive CLI; mutating authentication requests use CSRF
  protection. Password hashes, database credentials, facial images, embeddings, and model
  binaries are never sent to the browser or committed to Git.

## Start here

1. Follow [Phase 1 setup](docs/PHASE_1.md) to configure the local environment, run the API
   and web application, and create an administrator.
2. Follow [Phase 2](docs/PHASE_2.md) to install ML dependencies, run the synthetic pipeline,
   apply the ML migration, and open `/admin/ml`.
3. Follow [Phase 3](docs/PHASE_3.md) to install the optional vision runtime, check local
   model files, inspect/apply migration 0003, and run the student/admin workflows.
4. Read [the architecture guide](docs/ARCHITECTURE.md) for diagrams and a file-by-file
   orientation.
5. Use [the API reference](docs/API_DOCUMENTATION.md) and [the roadmap](docs/ROADMAP.md)
   for endpoint behavior and phase boundaries.
6. Review the [vision](docs/COMPUTER_VISION.md), [proctoring engine](docs/PROCTORING_ENGINE.md),
   [enrollment](docs/FACE_ENROLLMENT.md), and [privacy](docs/PROCTORING_PRIVACY.md) guides.
7. Learn the concepts in [ML fundamentals](docs/ML_FUNDAMENTALS.md),
   [the ML pipeline](docs/ML_PIPELINE.md), [model evaluation](docs/MODEL_EVALUATION.md), and
   the [dataset guide](docs/DATASET_GUIDE.md).

The root `.gitignore` excludes virtual environments, local `.env` files, local databases,
biometric data, and model artifacts. Never commit credentials or personal data.

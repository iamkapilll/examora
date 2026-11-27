# Examora AI

Examora AI is an online exam proctoring platform foundation. **Phases 1 and 2 are
implemented:** secure accounts, role-based access, a PostgreSQL-backed API, responsive
student and administrator workspaces, and a consent-based machine-learning engine.

> **Scope boundary:** Phase 2 does not run examinations, access live webcams, monitor
> students, or automatically accuse anyone. Training uses consented or clearly labelled
> synthetic data. Real biometric evaluation is pending consented facial samples. Later
> proctoring signals are intended to support human review rather than automatically accuse
> students.

## What is included

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Psycopg 3, PostgreSQL,
  Alembic, Argon2, and expiring JWTs in HttpOnly cookies.
- **Machine learning:** dataset validation, OpenCV preprocessing, SFace 128-D embeddings
  (Apache-2.0) with YuNet detection (MIT), KNN/SVM/Random Forest/Logistic Regression,
  session-separated evaluation, FAR/FRR/ROC-AUC, claimed-identity verification, Joblib
  artifacts, and PostgreSQL model metadata.
- **Frontend:** Next.js App Router, TypeScript, Tailwind CSS, shadcn/ui, Lucide React,
  Vitest, and responsive student and administrator workspaces, including `/admin/ml`.
- **Database:** two Alembic migrations are applied to the dedicated Examora Neon database:
  `0001_create_users` and `0002_create_ml_models`. Automated backend tests use an isolated
  in-memory SQLite database.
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
3. Read [the architecture guide](docs/ARCHITECTURE.md) for diagrams and a file-by-file
   orientation.
4. Use [the API reference](docs/API_DOCUMENTATION.md) and [the roadmap](docs/ROADMAP.md)
   for endpoint behavior and phase boundaries.
5. Learn the concepts in [ML fundamentals](docs/ML_FUNDAMENTALS.md),
   [the ML pipeline](docs/ML_PIPELINE.md), [model evaluation](docs/MODEL_EVALUATION.md), and
   the [dataset guide](docs/DATASET_GUIDE.md).

The root `.gitignore` excludes virtual environments, local `.env` files, local databases,
biometric data, and model artifacts. Never commit credentials or personal data.

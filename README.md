# Examora AI

Examora AI is an online examination platform with role-based accounts, question authoring,
scheduled delivery, timed attempts, autosaved answers, grading, published results, and
consent-based human-reviewed proctoring observations. **Phases 1–4 are implemented.** The
configured Neon database is at additive migration `0004_examination_platform`.

> Operational identity verification remains disabled pending consented real-data evaluation
> and threshold calibration. Proctoring signals support human review; they do not accuse
> students, apply penalties, change scores, or end examinations.

## What is included

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Psycopg 3, PostgreSQL,
  Alembic, Argon2, and expiring JWTs in HttpOnly cookies.
- **Examination engine:** owned question banks, randomized immutable exam snapshots,
  assignment and schedule controls, server-timed attempts, revision-aware autosave,
  automatic objective grading, administrator grading, moderated result publication,
  analytics, and student/admin WebSockets.
- **Machine learning and proctoring:** dataset validation, OpenCV preprocessing, SFace
  embeddings, four classifiers, session-separated evaluation, consented sampled webcam
  analysis, optional derived audio/browser observations, and human review.
- **Frontend:** Next.js App Router, TypeScript, Tailwind CSS, shadcn/ui, Lucide React,
  Vitest, student examination and result workflows, and administrator authoring, monitoring,
  grading, analytics, ML, and proctoring workspaces.
- **Privacy and security:** public registration is student-only; administrator accounts are
  created through an interactive CLI; mutating requests use CSRF protection; correct answers
  are not sent during attempts; raw camera/audio are not retained by examination monitoring.

## Start locally (PowerShell)

Use your configured local environment and existing administrator/student accounts. Do not
put database credentials in commands or commit `.env` files.

```powershell
Set-Location 'C:\Users\L E N O V O\Desktop\PROJECT-LEARNING\PROJECTS\examora-ai\backend'
.\.venv\Scripts\Activate.ps1
python -m alembic current
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

In a second PowerShell window:

```powershell
Set-Location 'C:\Users\L E N O V O\Desktop\PROJECT-LEARNING\PROJECTS\examora-ai\frontend'
npm run dev -- --hostname 127.0.0.1 --port 3001
```

Open `http://127.0.0.1:3001`. The API documentation is at `http://127.0.0.1:8001/docs`.
If using local PostgreSQL, first configure the local `backend/.env` and run
`python -m alembic upgrade head` from `backend`.

## Phase 4 demonstration data

The development-only, idempotent seed command creates or repairs one synthetic algebra exam
and can assign it to existing accounts. It refuses to run unless `APP_ENV=development` and
does not create accounts or choose default credentials. Use actual existing emails:

```powershell
Set-Location 'C:\Users\L E N O V O\Desktop\PROJECT-LEARNING\PROJECTS\examora-ai\backend'
python -m app.scripts.seed_demo_exam --admin-email 'existing-admin@example.com' --assign-email 'existing-student@example.com'
```

Do not run demo seeding against production or the configured Neon database. The Phase 4
migration is applied there, but no demonstration exam or student data was seeded.

## Guides

- [Phase 1 setup](docs/PHASE_1.md), [Phase 2](docs/PHASE_2.md), [Phase 3](docs/PHASE_3.md),
  and [Phase 4](docs/PHASE_4.md)
- [Architecture](docs/ARCHITECTURE.md), [API reference](docs/API_DOCUMENTATION.md), and
  [roadmap](docs/ROADMAP.md)
- [Examination workflow](docs/EXAMINATION_WORKFLOW.md), [engine rules](docs/EXAMINATION_ENGINE.md),
  [grading](docs/GRADING_ENGINE.md), and [WebSocket design](docs/WEBSOCKET_ARCHITECTURE.md)
- [Proctoring privacy](docs/PROCTORING_PRIVACY.md), [vision](docs/COMPUTER_VISION.md),
  [enrollment](docs/FACE_ENROLLMENT.md), and the Phase 2 ML guides

The root `.gitignore` excludes virtual environments, local `.env` files, local databases,
biometric data, and model artifacts. Never commit credentials or personal data.

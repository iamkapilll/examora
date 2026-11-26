# Examora AI

Examora AI is an online exam proctoring platform foundation. **Only Phase 1 is
implemented:** secure accounts, role-based access, a PostgreSQL-backed API, and a
responsive web workspace.

> **Scope boundary:** Phase 1 does not run examinations, access webcams, collect biometric
> data, evaluate students, or use machine learning. Later proctoring signals are intended
> to support human review rather than automatically accuse students.

## What is included

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Psycopg 3, PostgreSQL,
  Alembic, Argon2, and expiring JWTs in HttpOnly cookies.
- **Frontend:** Next.js App Router, TypeScript, Tailwind CSS, shadcn/ui, Lucide React,
  Vitest, and responsive student and administrator workspaces.
- **Database:** the first Alembic migration is applied to the dedicated Examora Neon
  database. Automated backend tests use an isolated in-memory SQLite database.
- **Privacy and security:** public registration is student-only; administrator accounts
  are created through an interactive CLI; mutating authentication requests use CSRF
  protection. Password hashes and database credentials are never sent to the browser.

## Start here

1. Follow [Phase 1 setup](docs/PHASE_1.md) to configure the local environment, run the API
   and web application, and create an administrator.
2. Read [the architecture guide](docs/ARCHITECTURE.md) for diagrams and a file-by-file
   orientation.
3. Use [the API reference](docs/API_DOCUMENTATION.md) and [the roadmap](docs/ROADMAP.md)
   for endpoint behavior and phase boundaries.

The root `.gitignore` excludes virtual environments, local `.env` files, local databases,
biometric data, and model artifacts. Never commit credentials or personal data.

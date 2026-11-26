# Phase 1: Full-stack foundation

Phase 1 delivers account registration and login, administrator provisioning, database
migrations, system health checks, and responsive role-aware workspaces. It deliberately
does not implement examinations, camera monitoring, biometrics, or machine learning.

## Prerequisites

- Python **3.12** (the project environment uses this version; it is not installed or
  changed automatically).
- Node.js **22.12 or newer** (the workspace was scaffolded with Node 24).
- npm, Git, and a PostgreSQL database reserved for Examora AI.
- The dedicated Examora Neon URL is kept only in the ignored `backend\.env` file.

## Local configuration

From the project root, copy the example only when creating a new local configuration:

```powershell
Copy-Item backend\.env.example backend\.env
```

If `backend\.env` already exists, **do not overwrite it**. Edit it locally and set:

```dotenv
APP_ENV=development
DATABASE_URL=postgresql://<user>:<password>@<host>/neondb?sslmode=require&channel_binding=require
JWT_SECRET_KEY=<random-secret-with-at-least-32-characters>
COOKIE_SECURE=false
COOKIE_SAMESITE=lax
```

`postgresql://` and `postgresql+psycopg://` URLs are accepted. SQLAlchemy switches the
plain PostgreSQL scheme to Psycopg 3 while preserving URL query parameters, including
Neon's SSL and channel-binding settings. Keep the actual URL and JWT secret in the local
`.env` file; never paste or commit them. To generate a secret without installing anything:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`COOKIE_SECURE=false` is only for local HTTP development. In production, set
`APP_ENV=production` and `COOKIE_SECURE=true`; production configuration is rejected if
Secure cookies are disabled. `SameSite=None` also requires Secure cookies.

## Install and migrate the backend

Run these commands from the project root. They use Python 3.12 explicitly and do not
silently select or install another Python version:

```powershell
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
Set-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

The dedicated `neondb` was verified before migration and is now at revision
`0001_create_users (head)`. `alembic check` reports no schema changes missing from the
migration history. The tests below use a separate in-memory database.

## Run the API

In a PowerShell window whose current directory is `backend`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8001
```

- Open API documentation at `http://127.0.0.1:8001/docs`.
- Liveness: `http://127.0.0.1:8001/health`.
- PostgreSQL readiness: `http://127.0.0.1:8001/ready`.

`/health` confirms the process is responding. `/ready` runs `SELECT 1` against the
configured database and returns HTTP 503 when it cannot connect.

## Run the frontend

Open another PowerShell window at the project root:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open `http://localhost:3000`. By default, Next.js rewrites same-origin `/api/*` requests
to `http://127.0.0.1:8001`. To use another backend address, set `BACKEND_URL` in the
frontend's ignored `.env.local` file and restart Next.js. The browser continues to call
the same-origin path, so the session cookie is sent and returned by the proxy.

## Create an administrator

After the backend environment and migration are ready:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.scripts.create_admin
```

The command prompts for a name, email, password, and confirmation. Password input is
hidden, must be at least 12 characters with a letter and a number, and is stored only as
an Argon2 hash. No administrator credentials are hardcoded. Public registration accepts
no role field and always creates a student.

## Tests and checks

Run from the project root:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check app tests

Set-Location ..\frontend
npm test
npm run lint
npm run typecheck
npm run build
```

Backend tests replace the database dependency with a temporary in-memory SQLite database;
they never connect to Neon. Frontend tests exercise login, registration, CSRF headers, and
unauthenticated route redirects.

## Learning guide

- **FastAPI routing:** `backend/app/main.py` mounts the account router under `/api/v1`;
  each route module groups endpoints by purpose.
- **Pydantic validation:** request models in `backend/app/schemas/auth.py` validate emails,
  field lengths, and unexpected fields before a handler runs.
- **SQLAlchemy sessions:** `backend/app/db/session.py` yields a short-lived session for
  each request and closes it even when a request fails.
- **Alembic migrations:** `backend/alembic/versions/0001_create_users.py` records the
  initial schema change; `alembic upgrade head` applies reviewed changes to the configured
  database.
- **Password hashing:** `backend/app/core/security.py` uses Argon2 so the stored password
  value cannot be used to recover the original password.
- **JWT authentication:** the API signs short-lived tokens and checks their expiry and
  account subject on authenticated requests.
- **HttpOnly cookies:** the browser stores the access token in a cookie JavaScript cannot
  read; `GET /api/v1/auth/me` restores the session after refresh.
- **CSRF:** state-changing auth requests require a CSRF cookie and matching
  `X-CSRF-Token` header.
- **Role-based access:** FastAPI loads the account from the database and checks its role
  before returning administrator data.
- **Next.js API integration:** `frontend/next.config.ts` keeps API calls same-origin;
  `frontend/src/lib/api.ts` adds CSRF headers and includes browser credentials.

For the API contracts and phase boundaries, see [API documentation](API_DOCUMENTATION.md)
and [the roadmap](ROADMAP.md).

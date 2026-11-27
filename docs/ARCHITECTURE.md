# Examora AI architecture

The application separates the browser experience, HTTP API, application rules, and persistence.
The browser never receives a password hash or a JWT in JavaScript-readable response data.

## Request and data flow

```mermaid
flowchart LR
    Browser["Browser<br/>Next.js App Router"]
    Proxy["Same-origin /api rewrite<br/>Next.js server"]
    API["FastAPI<br/>/api/v1"]
    Auth["Auth and role dependencies"]
    Service["Account services"]
    ORM["SQLAlchemy 2<br/>request-scoped session"]
    Neon[("Dedicated Neon<br/>PostgreSQL database")]

    Browser -->|"credentials: same-origin<br/>HttpOnly cookie + CSRF header"| Proxy
    Proxy -->|"forwards request cookies"| API
    API --> Auth
    Auth --> Service
    Service --> ORM
    ORM --> Neon
    Neon --> ORM
    API -->|"Set-Cookie is returned through rewrite"| Proxy
    Proxy --> Browser
```

Phase 3 adds a consented observation path. The browser samples frames only during an
explicitly accepted session. FastAPI validates and analyzes each frame in memory with
YuNet, MediaPipe Tasks, and the existing Phase 2 quality/SFace components. Raw frames are
discarded; eligible observations are stored as events for student history and administrator
review. Derived browser and audio-level signals follow the same event path. Operational
identity verification is gated off until real-data calibration is approved.

Phase 4 adds a separate examination workflow. Admin requests author exams and question banks;
student requests create assigned, server-timed attempts from immutable question snapshots.
Answers autosave over REST and are graded from server-side snapshots. A background lifecycle
sweep expires overdue attempts and advances exam state. Authenticated WebSockets send status
and monitoring updates, while REST/database state remains authoritative. See
[the examination engine](EXAMINATION_ENGINE.md) and [WebSocket design](WEBSOCKET_ARCHITECTURE.md).

The rewrite keeps browser requests on the Next.js origin, so the browser can send the
HttpOnly session cookie without enabling cross-origin credential sharing. The API accepts
the configured database URL through SQLAlchemy's URL parser, selecting Psycopg 3 while
retaining Neon options such as `sslmode` and `channel_binding`.

## Authentication and authorization

```mermaid
sequenceDiagram
    actor User
    participant Web as Next.js
    participant API as FastAPI
    participant DB as PostgreSQL
    User->>Web: Open sign-in or registration
    Web->>API: GET /api/v1/auth/csrf
    API-->>Web: CSRF token body + readable CSRF cookie
    Web->>API: POST auth request + matching X-CSRF-Token
    API->>DB: Verify or create account
    DB-->>API: Account row
    API-->>Web: Safe account fields + HttpOnly access cookie
    Web->>API: GET /api/v1/auth/me on page load
    API->>DB: Resolve active account from JWT subject
    DB-->>API: Current account and role
    API-->>Web: Account profile
    Note over API,DB: Administrator routes check the database-backed role on every request.
```

Passwords are hashed with Argon2. Access tokens are signed and expire after a configured
short lifetime. The JWT is only set as an HttpOnly cookie; state-changing auth endpoints
require a double-submit CSRF token in a custom header. Student/admin checks are made by
FastAPI dependencies using the account loaded from PostgreSQL, never by trusting a role
provided by the browser.

## Main project files

| File or directory | Purpose |
| --- | --- |
| `backend/app/main.py` | Creates the FastAPI application, installs versioned routes, and normalizes safe error responses. |
| `backend/app/api/router.py` | Groups application endpoints under `/api/v1`; system health routes remain at the root. |
| `backend/app/api/routes/auth.py` | CSRF bootstrap, student registration, login, logout, and profile endpoints. |
| `backend/app/api/routes/admin.py` | Admin-only overview with actual account counts. |
| `backend/app/api/routes/system.py` | Liveness and database-readiness checks. |
| `backend/app/api/routes/proctoring.py` | Student consent/enrollment/session APIs and administrator event review APIs. |
| `backend/app/api/routes/examinations.py` | Admin exam authoring, question banks, assignments, monitoring, grading, results, analytics, and student exam/attempt/result APIs. |
| `backend/app/api/routes/exam_websockets.py` | Origin-checked, cookie-authenticated student attempt and admin monitoring sockets. |
| `backend/app/core/config.py` | Validates environment-backed settings and protects production cookie configuration. |
| `backend/app/core/security.py` | Argon2 password helpers and signed, expiring JWT helpers. |
| `backend/app/dependencies/auth.py` | Request-scoped database, authentication, CSRF, and role dependencies. |
| `backend/app/db/session.py` | Creates the SQLAlchemy engine and yields/cleans a session per request. |
| `backend/app/db/connection.py` | Selects Psycopg 3 without dropping PostgreSQL URL query parameters. |
| `backend/app/models/user.py` | SQLAlchemy `users` table and student/admin role values. |
| `backend/app/models/proctoring.py` | Consent, encrypted face enrollment, proctoring sessions, and reviewable events. |
| `backend/app/models/examination.py` | Question banks, questions, exams, assignments, attempts, answers, grades, and results. |
| `backend/app/exams/` | Examination catalog, immutable snapshots, attempt lifecycle, autosave, grading, analytics, and process-local live connections. |
| `backend/app/proctoring/` | Frame validation, YuNet/MediaPipe analysis, approximate pose/gaze, rules, audio/browser signals, encryption, enrollment, and session services. |
| `backend/alembic/versions/0003_create_proctoring.py` | Additive Phase 3 schema migration; applied to Neon. |
| `backend/alembic/versions/0004_examination_platform.py` | Additive Phase 4 schema migration; applied to configured Neon. |
| `backend/app/schemas/` | Pydantic request validation and safe response shapes. |
| `backend/app/services/auth.py` | Account creation, password verification, and duplicate-email handling. |
| `backend/app/scripts/create_admin.py` | Interactive administrator provisioning; credentials are not hardcoded. |
| `backend/alembic/env.py` | Connects Alembic to the configured database and model metadata. |
| `backend/alembic/versions/0001_create_users.py` | Initial users-table schema migration. |
| `backend/tests/` | Backend endpoint, auth, role, CSRF, and URL tests; SQLite is isolated from Neon. |
| `frontend/next.config.ts` | Same-origin rewrite from browser `/api/*` requests to FastAPI. |
| `frontend/src/lib/api.ts` | Typed fetch wrapper, CSRF headers, cookie credentials, and safe API errors. |
| `frontend/src/components/auth-provider.tsx` | Restores the current account from the HttpOnly cookie on refresh. |
| `frontend/src/components/route-guards.tsx` | Loading, guest, and role-aware client route handling. |
| `frontend/src/components/dashboard-shell.tsx` | Responsive role-specific navigation and account controls. |
| `frontend/src/app/dashboard/page.tsx` | Redirects students to the examination workspace. |
| `frontend/src/components/student-exams-page.tsx` | Assignment-filtered student examination list. |
| `frontend/src/components/examination-attempt-workspace.tsx` | Timed attempt, autosave, navigation, proctoring preview, and submission UI. |
| `frontend/src/components/admin-examination-workspace.tsx` | Admin exam authoring, assignment, monitoring, grading, results, and analytics UI. |
| `frontend/src/lib/examinations.ts` | Typed examination API and WebSocket configuration. |
| `frontend/src/app/proctoring/` | Student consent, camera, enrollment, session controls, diagnostics, and event history. |
| `frontend/src/app/admin/proctoring/` | Administrator session and event review workspace. |
| `frontend/src/app/admin/` | Admin examination workspaces alongside account, ML, and proctoring features. |
| `frontend/src/app/settings/page.tsx` | Displays real profile and account status information. |
| `frontend/src/components/ui/` | shadcn/ui components used across the interface. |
| `frontend/src/components/auth-flow.test.tsx` | Authentication form and protected-route tests. |
| `.github/workflows/ci.yml` | Reproducible test, lint, type-check, and build workflow. |

## Design and privacy decisions

- PostgreSQL is the only live-app database. Tests use an in-memory SQLite engine and do not
  connect to or seed the Neon project.
- No SQLAlchemy `create_all()` runs at application startup; schema changes are explicit,
  reviewable Alembic migrations.
- Authentication responses use a dedicated user schema so password hashes never leave the
  backend.
- Client-side route guards improve navigation but are not a security boundary: protected
  API endpoints enforce the active user and role on the server.
- Proctoring events are observations, not decisions. No automatic accusation, penalty, or
  examination termination is implemented. Camera and microphone permission requests are
  initiated only by the student workflow after consent.
- Phase 3 and Phase 4 tables are created by additive migrations 0003 and 0004; both are
  applied to the configured Neon database.
- Examination answer keys stay in server-side question snapshots. Student result detail only
  includes keys and explanations when the exam's answer-release time has arrived.
- The WebSocket connection manager is in-process memory. Multi-worker fanout requires a
  shared broker before horizontally scaling the real-time service.

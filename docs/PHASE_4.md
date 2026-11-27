# Phase 4: Examination platform and real-time integration

Phase 4 implements examination authoring and delivery on top of Phases 1–3. It includes
question banks, scheduling, student assignments, server-timed attempts, autosave, automatic
and manual grading, result publication, analytics, monitoring, and authenticated WebSockets.
Phase 5 work is outside this implementation.

## Database migration

Migration `0004_examination_platform` adds question banks, questions and options, exams,
exam-question snapshots, assignments, attempts, answers, grade records, and results. It also
adds an optional exam-attempt reference to proctoring sessions. It is additive and follows
`0003_create_proctoring`. The configured Neon database is at `0004_examination_platform`.

For a new or local database, configure `backend/.env`, then run these commands in PowerShell:

```powershell
Set-Location 'C:\Users\L E N O V O\Desktop\PROJECT-LEARNING\PROJECTS\examora-ai\backend'
.\.venv\Scripts\Activate.ps1
python -m alembic upgrade head
python -m alembic current
```

The database URL is read from the environment. Do not paste credentials into source control
or documentation. Automated tests use isolated SQLite databases.

## Start the app

Start the API from `backend`:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Start the web app in another PowerShell window:

```powershell
Set-Location 'C:\Users\L E N O V O\Desktop\PROJECT-LEARNING\PROJECTS\examora-ai\frontend'
npm run dev -- --hostname 127.0.0.1 --port 3001
```

The client derives the default WebSocket host from the current page and port 8001. For a
different API host, set `NEXT_PUBLIC_EXAM_WS_URL` to its `ws://` or `wss://` base URL and set
the matching browser origin in backend `WEBSOCKET_ALLOWED_ORIGINS`.

## Demo seed (development only)

`app.scripts.seed_demo_exam` creates or repairs a synthetic algebra question bank and exam.
The script requires `APP_ENV=development`, an existing admin email, and uses existing student
emails supplied with repeated `--assign-email` arguments. It never creates users and never
sets demo passwords.

```powershell
Set-Location 'C:\Users\L E N O V O\Desktop\PROJECT-LEARNING\PROJECTS\examora-ai\backend'
python -m app.scripts.seed_demo_exam --admin-email 'existing-admin@example.com' --assign-email 'existing-student@example.com'
```

Pass multiple `--assign-email` options to assign multiple existing students. The command is
idempotent. The configured Neon database has not been seeded; use a development database.

## User interfaces

- Students: `/exams`, `/exams/{exam_id}`, `/exams/{exam_id}/attempt?attemptId=...`, `/results`,
  and `/results/{result_id}`.
- Administrators: `/admin/exams`, `/admin/exams/new`, `/admin/exams/{exam_id}`,
  `/admin/question-bank`, `/admin/monitoring`, `/admin/grading`, `/admin/results`, and
  `/admin/analytics`.
- API reference: `/docs`.

For a full test sequence, follow [the examination workflow](EXAMINATION_WORKFLOW.md). For
endpoint paths and access rules, see [the API reference](API_DOCUMENTATION.md).

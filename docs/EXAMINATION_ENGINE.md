# Examination engine

The examination engine is split between the catalog (`app/exams/catalog.py`), attempt and
grading services (`app/exams/attempts.py`), REST routes, and normalized SQLAlchemy models.
PostgreSQL is authoritative; the browser only submits user answers and displays server state.

## Authoring and scheduling

An administrator creates an exam, adds questions from an owned question bank, sets marks,
time window, duration, attempt limit, randomization, proctoring options, and optional answer
release time, then publishes it and assigns students. Validation checks that the question set
and marks are usable before publication. Once an attempt exists, edits that would change its
exam content are restricted; an attempt receives immutable snapshots of its question and
answer data at creation.

Effective availability is computed from stored status and UTC schedule boundaries. Only
assigned students can see or start the exam. Start requests also check the account, active
assignment, exam status/window, attempt limit, existing active attempt, and proctoring
readiness where required. The server records `started_at` and derives `expires_at` from the
duration and exam end boundary.

## Attempt and autosave lifecycle

An attempt moves through `in_progress` to `submitted` or `expired`. Every attempt has a
server-side expiry. A periodic application sweep finalizes due attempts and updates exam
lifecycle state; request paths also verify expiry before accepting writes. A student may
resume their own active attempt. Ownership is enforced in database queries for attempt,
answer, and result operations.

Each question answer has a client revision. Autosave accepts a newer revision and rejects an
older one, making retries safe after a lost response. The answer payload is validated against
the snapshotted question type and option IDs. Saving an answer never changes marks. Student
attempt responses contain question text/options but omit correct options, explanations, and
grading records.

Submission is idempotent. The first successful submission finalizes the attempt and creates or
updates its result. Repeated submission returns the finalized state rather than generating a
second grade or result. If the deadline passes first, the server finalizes the attempt as
expired.

## Randomization and integrity

Question and option randomization happens server-side for each attempt. The saved order and
question content are stored in an attempt snapshot so a retry or reconnect uses the same
content. The frontend never determines official marks or deadlines. REST APIs remain the
source of truth if the WebSocket is unavailable.

## Data and access boundaries

- Questions and options belong to administrator-owned banks.
- Exam assignments bind an exam to existing student accounts.
- Attempt answers bind to an attempt and snapshotted exam question.
- Result visibility requires publication. Answer keys and explanations are included only
  after the exam's configured answer-release time.
- Admin endpoints include grading and unpublished results; student endpoints query by the
  authenticated student ID.
- Proctoring observations are associated with an exam attempt when the proctored attempt
  starts. Proctoring does not affect attempt state, marks, or result publication.

See [grading rules](GRADING_ENGINE.md), [WebSocket design](WEBSOCKET_ARCHITECTURE.md), and the
[workflow walkthrough](EXAMINATION_WORKFLOW.md).

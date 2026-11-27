# API reference

Interactive Swagger documentation is available at `/docs` while the API is running.
Account, ML metadata, and examination REST endpoints are versioned under `/api/v1`; liveness
and readiness remain at the root. JSON errors use a safe `detail` field and never return password hashes,
token signing secrets, facial images, embeddings, or model binaries.

## Authentication and CSRF flow

Before any state-changing authentication request, call `GET /api/v1/auth/csrf`. The
response includes a CSRF token in its JSON body and sets a separate readable cookie. Send
the returned value in the `X-CSRF-Token` header on registration, login, and logout. The
cookie and header must match.

The browser must retain cookies (`credentials: "same-origin"`). Login sets the JWT as an
HttpOnly, SameSite cookie; the JWT is not included in the JSON response. Secure-cookie
behavior is controlled by backend configuration.

## Endpoints

| Method | Path | Purpose | Access |
| --- | --- | --- | --- |
| `GET` | `/health` | Process liveness. | Public |
| `GET` | `/ready` | PostgreSQL readiness check. | Public |
| `GET` | `/api/v1/auth/csrf` | Issue a CSRF token cookie and body token. | Public |
| `POST` | `/api/v1/auth/register` | Create a student account; returns HTTP 201. | CSRF required |
| `POST` | `/api/v1/auth/login` | Verify credentials and set an HttpOnly cookie. | CSRF required |
| `POST` | `/api/v1/auth/logout` | Clear the auth and CSRF cookies. | CSRF required |
| `GET` | `/api/v1/auth/me` | Return the current safe account profile. | Authenticated |
| `GET` | `/api/v1/admin/overview` | Return real student/admin/active account counts and the current admin. | Admin |
| `GET` | `/api/v1/ml/status` | Return ML backend, dataset readiness, thresholds, algorithms, and local artifact counts. | Admin |
| `GET` | `/api/v1/ml/models` | Return registered model summaries, newest first. | Admin |
| `GET` | `/api/v1/ml/models/{model_id}` | Return full stored metadata for one model. | Admin |
| `GET` | `/api/v1/ml/models/{model_id}/evaluation` | Return the stored measured evaluation report; HTTP 404 when absent. | Admin |

ML endpoints read stored metadata only. They never start training, load a model artifact
for public inference, or expose facial identification or verification routes. Mutating
requests still require the Phase 1 CSRF token; these ML endpoints are read-only.

## Phase 3 proctoring

Student endpoints require a student account. Administrator review endpoints require an
administrator account. Mutations require the existing CSRF header. Consent must match the
current configured policy version before enrollment or a session can start. See
[Phase 3 setup](PHASE_3.md) for model installation and migration instructions, and the
[privacy guide](PROCTORING_PRIVACY.md) for collection and retention details.

| Method | Path | Purpose | Access |
| --- | --- | --- | --- |
| `GET` | `/api/v1/proctoring/consent` | Read consent status for the current policy. | Student |
| `POST` | `/api/v1/proctoring/consent` | Grant or withdraw consent; withdrawal deletes enrollment and stops active capture. | Student + CSRF |
| `GET` | `/api/v1/proctoring/enrollment` | Read safe enrollment metadata. | Student |
| `POST` | `/api/v1/proctoring/enrollment` | Enroll from 1–8 sampled frames with real SFace. | Student + CSRF |
| `DELETE` | `/api/v1/proctoring/enrollment` | Delete the student's encrypted template. | Student + CSRF |
| `GET` | `/api/v1/proctoring/rules` | Read the observational event catalog. | Student |
| `POST` | `/api/v1/proctoring/sessions` | Start a consented session. | Student + CSRF |
| `GET` | `/api/v1/proctoring/sessions` | List the student's session history. | Student |
| `GET` | `/api/v1/proctoring/sessions/{session_id}` | Read an owned session. | Student |
| `GET` | `/api/v1/proctoring/sessions/{session_id}/events` | Read events for an owned session. | Student |
| `POST` | `/api/v1/proctoring/sessions/{session_id}/frames` | Analyze a sampled webcam frame in memory. | Student + CSRF |
| `POST` | `/api/v1/proctoring/sessions/{session_id}/events/browser` | Record an allowlisted browser/device observation. | Student + CSRF |
| `POST` | `/api/v1/proctoring/sessions/{session_id}/events/audio` | Analyze derived levels or record microphone availability. | Student + CSRF |
| `POST` | `/api/v1/proctoring/sessions/{session_id}/complete` | Complete an owned session. | Student + CSRF |
| `POST` | `/api/v1/proctoring/sessions/{session_id}/terminate` | Stop an owned session. | Student + CSRF |
| `GET` | `/api/v1/admin/proctoring/sessions` | Filter and page session summaries. | Admin |
| `GET` | `/api/v1/admin/proctoring/sessions/{session_id}` | Read session, student identity, and event timeline. | Admin |
| `GET` | `/api/v1/admin/proctoring/events` | Filter events by status, category, severity, or session. | Admin |
| `PATCH` | `/api/v1/admin/proctoring/events/{event_id}/review` | Save review status and note. | Admin + CSRF |
| `GET` | `/api/v1/admin/proctoring/rules` | Read rule catalog and no-automatic-action flags. | Admin |
| `POST` | `/api/v1/admin/proctoring/retention/cleanup` | Apply configured enrollment, event, and session retention. | Admin + CSRF |

The frame endpoint accepts base64 JPEG, PNG, or WebP under configured limits. It returns
detection/quality/pose/gaze availability and observed values without a raw image or
embedding. Enrollment status responses similarly return model and sample metadata only.
The operational identity decision path is disabled by default and requires both the
runtime feature flag and calibration approval setting. These endpoints do not take
automatic action against students.

## Phase 4 examinations

All writes require the existing CSRF header. Admin APIs require an administrator. Student
attempt and result APIs require the owning student; exam discovery only returns that
student's active assignments. Detailed payload shapes and lifecycle rules are documented
in [the examination engine](EXAMINATION_ENGINE.md).

| Method | Path | Purpose | Access |
| --- | --- | --- | --- |
| `GET` | `/api/v1/exams` | List the current student's assigned exams; optional `category` filter. | Student |
| `GET` | `/api/v1/exams/{exam_id}` | Read an assigned exam, readiness, consent, and own attempt history. | Student |
| `POST` | `/api/v1/exams/{exam_id}/attempts` | Start a server-timed attempt. | Student + CSRF |
| `GET` | `/api/v1/attempts/{attempt_id}` | Read an owned attempt without correct answers. | Student |
| `PUT` | `/api/v1/attempts/{attempt_id}/answers/{exam_question_id}` | Autosave an answer and client revision. | Student + CSRF |
| `POST` | `/api/v1/attempts/{attempt_id}/submit` | Submit once or receive the already-finalized attempt. | Student + CSRF |
| `GET` | `/api/v1/attempts/{attempt_id}/result` | Read the result when published. | Student |
| `GET` | `/api/v1/results` | List published results owned by the student. | Student |
| `GET` | `/api/v1/results/{result_id}` | Read a published result and any released answer key. | Student |
| `GET` | `/api/v1/admin/exams` | Search/filter administrator-owned exams. | Admin |
| `POST` | `/api/v1/admin/exams` | Create an exam. | Admin + CSRF |
| `GET` / `PATCH` / `DELETE` | `/api/v1/admin/exams/{exam_id}` | Read, update, delete or archive an exam. | Admin / Admin + CSRF |
| `POST` | `/api/v1/admin/exams/{exam_id}/publish` | Publish a validated exam. | Admin + CSRF |
| `POST` | `/api/v1/admin/exams/{exam_id}/complete` | Complete an exam. | Admin + CSRF |
| `POST` | `/api/v1/admin/exams/{exam_id}/archive` | Archive an exam. | Admin + CSRF |
| `PUT` | `/api/v1/admin/exams/{exam_id}/questions` | Replace exam question set and marks. | Admin + CSRF |
| `GET` / `POST` | `/api/v1/admin/question-banks` | List or create question banks. | Admin / Admin + CSRF |
| `GET` / `POST` | `/api/v1/admin/question-banks/{bank_id}/questions` | List or add questions. | Admin / Admin + CSRF |
| `PATCH` / `DELETE` | `/api/v1/admin/questions/{question_id}` | Update or remove a question. | Admin + CSRF |
| `GET` / `POST` | `/api/v1/admin/exams/{exam_id}/assignments` | List or bulk-assign students. | Admin / Admin + CSRF |
| `DELETE` | `/api/v1/admin/exams/{exam_id}/assignments/{student_id}` | Revoke an assignment when lifecycle rules allow. | Admin + CSRF |
| `GET` | `/api/v1/admin/students` | Search eligible student accounts. | Admin |
| `GET` | `/api/v1/admin/exams/{exam_id}/monitoring` | Read assignment, attempt, and connection snapshot. | Admin |
| `GET` | `/api/v1/admin/exams/{exam_id}/attempts` | List attempts for administrator review. | Admin |
| `GET` | `/api/v1/admin/attempts/{attempt_id}` | Inspect attempt answers and grading state. | Admin |
| `GET` | `/api/v1/admin/grading/queue` | List attempts needing manual grading. | Admin |
| `POST` | `/api/v1/admin/attempts/{attempt_id}/grade` | Save manual grade records and feedback. | Admin + CSRF |
| `GET` | `/api/v1/admin/results` | List results, including unpublished results. | Admin |
| `POST` | `/api/v1/admin/attempts/{attempt_id}/publish-result` | Publish a result. | Admin + CSRF |
| `GET` | `/api/v1/admin/analytics` | Read aggregate exam and question performance. | Admin |

Attempt autosaves use monotonically increasing client revisions; an older revision cannot
overwrite a newer saved answer. Server timestamps define expiry and finalization. Duplicate
submission returns the existing finalized record. Objective question types are auto-graded;
short and long answers remain pending until an administrator grades them. Publishing is a
separate action. The student response omits result data before publication and omits correct
answers/explanations until `answer_release_at`.

## Phase 4 WebSockets

WebSockets authenticate using the same HttpOnly `access_token` cookie and check the browser
`Origin` against `WEBSOCKET_ALLOWED_ORIGINS`. The student endpoint is
`/ws/v1/exams/attempts/{attempt_id}`; administrators connect to
`/ws/v1/admin/exams/{exam_id}/monitoring`. Clients may send JSON `{"type":"heartbeat"}` or
`{"type":"sync"}` messages. Messages are capped at 8 KiB. Origin, authentication, role,
and ownership failures close the connection. REST remains available when a socket reconnects.

Live connection state is process-local, so connection indicators and fanout describe only the
current API process. Do not run multiple API workers for real-time monitoring until a shared
broker is introduced. See [the WebSocket architecture](WEBSOCKET_ARCHITECTURE.md).

## Request shapes

Registration:

```json
{
  "full_name": "Avery Student",
  "email": "avery@example.com",
  "password": "at-least-12-characters"
}
```

Login:

```json
{
  "email": "avery@example.com",
  "password": "your-account-password"
}
```

Registration rejects unknown fields, including `role`. The server sets the role to
`student`; administrators are created by the CLI. Passwords must be between 12 and 128
characters at registration.

## Responses and errors

Successful registration and login return safe user fields (`id`, `full_name`, `email`,
`role`, `is_active`, `created_at`, and `updated_at`). Neither response includes a
password hash or JWT. Login also rotates the CSRF cookie.

Common statuses:

- `401` — missing/invalid session or invalid login credentials.
- `403` — missing/mismatched CSRF token or insufficient role.
- `409` — duplicate registration email.
- `422` — invalid request fields.
- `503` — database readiness check failed.

Validation errors omit the submitted input values. Unexpected server errors return a
generic message; structured server logs record an event and exception type without
returning internals to the caller.

# Phase 1 and Phase 2 API reference

Interactive Swagger documentation is available at `/docs` while the API is running.
Account and ML metadata endpoints are versioned under `/api/v1`; liveness and readiness
remain at the root. JSON errors use a safe `detail` field and never return password hashes,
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

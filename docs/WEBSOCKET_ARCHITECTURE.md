# WebSocket architecture

Phase 4 uses authenticated WebSockets for lightweight attempt status and administrator
monitoring updates. The clients use REST for exam content, answer autosave, submission,
grading, and results. WebSocket messages do not carry answer keys or answer content.

## Endpoints and authentication

- Student attempt: `/ws/v1/exams/attempts/{attempt_id}`
- Admin monitoring: `/ws/v1/admin/exams/{exam_id}/monitoring`

The browser supplies the same HttpOnly `access_token` cookie used by the REST API. The server
validates the origin against comma-separated `WEBSOCKET_ALLOWED_ORIGINS`, reloads the active
user from the database, and checks role and attempt ownership before accepting a socket.
Invalid origin, session, role, or resource requests are closed with an appropriate 44xx code.

## Messages

After connecting, a student receives current attempt status and expiry. An admin receives a
monitoring snapshot with assigned students, attempts, and connection state. Clients can send
`{"type":"heartbeat"}` or `{"type":"sync"}`. The server acknowledges heartbeats, sends
periodic heartbeats during inactivity, and returns current state on sync. Payloads are capped
at 8 KiB; other message types are rejected.

Attempt start, answer save, submission, proctoring observations, and connection changes
publish small state updates to registered admin sockets. Admin monitoring can also request a
full current snapshot. The frontend reconnects with backoff and refreshes from the REST API;
the UI treats socket updates as hints, not canonical state.

## Deployment boundary

The connection registry is an in-memory process-local manager. It supports the current
single-process API and does not fan events across multiple Uvicorn workers or replicas. A
shared pub/sub broker is required before horizontal scaling. Configure the WebSocket origin
allowlist for the actual frontend origins, use TLS (`wss://`) outside local development, and
keep REST permissions and CSRF protections in place for mutations.

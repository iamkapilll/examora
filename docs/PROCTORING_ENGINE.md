# Proctoring engine and API

The backend package `backend/app/proctoring/` owns configuration, frame validation,
detection, landmarks, head pose, gaze, audio/browser normalization, rules, enrollment,
identity verification, sessions, and event review. It returns observations for a human
reviewer. No rule makes an accusation, penalty, or exam-ending decision.

## Student endpoints

All paths below are under `/api/v1`. Requests require the authenticated student's JWT
cookie. Every mutation also requires the existing `X-CSRF-Token` header.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/proctoring/consent` | Read current-policy consent state. |
| `POST` | `/proctoring/consent` | Grant or withdraw consent; withdrawal deletes enrollment and ends active capture. |
| `GET` | `/proctoring/enrollment` | Read safe enrollment metadata only. |
| `POST` | `/proctoring/enrollment` | Enroll from 1–8 sampled frames using real SFace only. |
| `DELETE` | `/proctoring/enrollment` | Delete the student's encrypted template. |
| `GET` | `/proctoring/rules` | Read the observational event catalog. |
| `POST` | `/proctoring/sessions` | Start one consented student-owned session. |
| `GET` | `/proctoring/sessions` | Read the student's session history. |
| `GET` | `/proctoring/sessions/{id}` | Read an owned session. |
| `GET` | `/proctoring/sessions/{id}/events` | Read events for an owned session. |
| `POST` | `/proctoring/sessions/{id}/frames` | Validate and analyze one sampled frame. |
| `POST` | `/proctoring/sessions/{id}/events/browser` | Record an allowlisted browser/device observation. |
| `POST` | `/proctoring/sessions/{id}/events/audio` | Analyze derived audio levels or record mic availability. |
| `POST` | `/proctoring/sessions/{id}/complete` | Complete an owned session. |
| `POST` | `/proctoring/sessions/{id}/terminate` | Stop an owned session. |

## Administrator endpoints

Administrator access is checked against the database-backed role on every request.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/admin/proctoring/sessions` | Filter and page session summaries with actual student identity and review counts. |
| `GET` | `/admin/proctoring/sessions/{id}` | Read a session, student, and timeline. |
| `GET` | `/admin/proctoring/events` | Filter review queue by status, category, severity, or session. |
| `PATCH` | `/admin/proctoring/events/{id}/review` | Store review status, reviewer, timestamp, and note. |
| `GET` | `/admin/proctoring/rules` | Read the rule catalog and no-automatic-action flags. |
| `POST` | `/admin/proctoring/retention/cleanup` | Delete expired biometric templates, events, and closed sessions. |

## Limits and event behavior

- Frame bodies are capped before decode and again after decode; frames must be JPEG, PNG,
  or WebP within configured dimensions.
- A session has a configured frame budget and minimum frame interval. API guards limit
  frame, enrollment, session-creation, audio, and browser-event requests per user.
- Rule thresholds, event cooldowns, max session duration, and retention durations use
  `PROCTORING_` environment settings. See `.env.example` and `config.py`.
- Rule events default to `pending` review. Admin status values are `pending`, `in_review`,
  `reviewed`, and `dismissed`.
- An overlong session expires because of its configured observation-window limit. No
  behavioral event automatically terminates a session or examination.
- Rate limits are process-local; horizontal deployments need a shared limiter.

## Event families

Vision: face absent, multiple faces, poor frame, detector/landmarker unavailable, unusual
head pose, gaze estimate away, and gated identity outcomes. Browser/device: hidden tab,
window blur, fullscreen exit, camera availability, and interruption. Audio: microphone
availability and sustained derived sound level. These event names describe the signal, not
a conclusion about a student's intent.

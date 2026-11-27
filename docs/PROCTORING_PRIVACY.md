# Proctoring privacy and retention

Proctoring collection starts only after a student explicitly accepts the current biometric
consent policy. A student can withdraw consent or delete their enrollment from
`/proctoring`. Withdrawal deletes the stored template and stops any active capture session.

## Data handling

| Data | Processing and storage |
| --- | --- |
| Webcam frames | Sampled only during a session or enrollment. Sent to the API over the authenticated request, decoded in memory, and discarded. No continuous video or raw-image column. |
| Face enrollment | Real SFace 128-D vectors are encrypted before database storage. API responses never include vectors or ciphertext. |
| Face/pose/gaze diagnostics | Detection boxes and approximate pose/gaze values are returned to the student UI. Eligible event summaries may be stored without the image. |
| Browser activity | Allowlisted signals such as tab-hidden, window-blur, fullscreen exit, and device availability; best-effort only. |
| Audio | The browser sends derived RMS/peak levels and a duration window. No raw audio, recording, transcription, or voice identity. |
| Session/event rows | Store session owner, timestamps, counts, event category/severity, review status, and bounded metadata. An administrator may add a review note. |
| Authentication | Existing HttpOnly JWT cookie, database-backed role check, and double-submit CSRF protection. |

## Default retention

| Record | Default |
| --- | ---: |
| Encrypted biometric enrollment | 180 days from enrollment |
| Proctoring events | 90 days from observation |
| Closed sessions | 365 days from session start |
| Consent audit | Retained until account deletion; withdrawal is timestamped |

Retention values are configurable with `PROCTORING_BIOMETRIC_RETENTION_DAYS`,
`PROCTORING_EVENT_RETENTION_DAYS`, and `PROCTORING_SESSION_RETENTION_DAYS`. Cleanup is
explicit rather than a background job: an administrator can call
`POST /api/v1/admin/proctoring/retention/cleanup`, and deployments should schedule that
operation. Event/session retention cleanup is based on database timestamps.

## Human review and limits

Face absence, extra faces, gaze estimates, head pose, loudness, and browser focus are
ambiguous signals. They can be affected by lighting, camera framing, disability, movement,
device problems, and normal behavior. The rule engine only emits observations for review.
No automatic cheating accusation, penalty, identity rejection consequence, or exam
termination is implemented.

Operational face verification is disabled pending consented real-data evaluation and
threshold calibration. Browser monitoring is not tamper-proof and cannot observe other
devices. Proctoring events should not be treated as a complete record of student activity.

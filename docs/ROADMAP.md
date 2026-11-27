# Examora AI roadmap

Phases 1–4 are implemented. The configured Neon database is at migration
`0004_examination_platform`; demonstration exam data was not seeded there. Operational
identity verification remains disabled until consented real-data evaluation and calibration
are complete.

| Phase | Scope | Status |
| --- | --- | --- |
| 1. Full-stack foundation | Accounts, roles, secure sessions, PostgreSQL/Alembic, responsive workspaces, API tests. | **Implemented** |
| 2. Machine learning engine | Dataset validation, OpenCV preprocessing, SFace embeddings, four classifiers, session-aware evaluation, model registry, admin workspace, notebooks, and documentation. | **Implemented** (real biometric evaluation pending consented data) |
| 3. Computer vision and proctoring | Explicit-consent sampled webcam analysis, optional derived audio/browser observations, encrypted enrollment, session history, and administrator review; no automatic accusations or penalties. | **Implemented** (operational identity verification gated) |
| 4. Examination platform and real-time integration | Authoring, question banks, assignments, timed attempts, autosave, grading, result publication, analytics, monitoring, and student/admin WebSockets. | **Implemented** |
| 5. MLOps and production readiness | Deployment automation, monitoring, model lifecycle controls, and operational hardening. | **Not part of this implementation** |

## Phase 4 boundaries

- Attempts require an active assignment and are constrained by the exam schedule and attempt
  limit. The server controls start, expiry, submission, and scoring state.
- Attempt question content is copied into an immutable snapshot; answer keys are never
  included in student attempt responses.
- Choice questions are graded automatically. Short and long answers remain pending until an
  administrator grades them. Scores and answer explanations become visible only according
  to result publication and answer-release policy.
- WebSocket events are live convenience updates. REST and PostgreSQL remain authoritative.
  The current connection registry is process-local and is intended for a single API process.
- Proctoring requires explicit consent and browser permission. Frames and microphone samples
  are processed transiently; stored event observations are for human review only.
- The development demo seed uses synthetic content, requires `APP_ENV=development`, and
  attaches to existing accounts only. Do not use it against production.

## Earlier phase boundaries

- Registration creates student accounts only; administrator provisioning is an operator
  CLI command.
- Phase 2 training and evaluation use consented or clearly labelled synthetic data; artifacts
  remain in ignored local directories.
- Phase 3 accepts real SFace embeddings for enrollment, but operational identity decisions
  remain gated on real-data evaluation and calibration.
- Future model operations and deployment automation are outside Phase 4.

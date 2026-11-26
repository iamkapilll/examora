# Examora AI roadmap

Only **Phase 1** below is implemented. No later-phase behavior is enabled by a placeholder
or implied by a dashboard card.

| Phase | Scope | Status |
| --- | --- | --- |
| 1. Full-stack foundation | Accounts, roles, secure sessions, PostgreSQL/Alembic, responsive workspaces, API tests. | **Implemented** |
| 2. Machine learning engine | Dataset and evaluation planning, reproducible model training, validation and documentation. | Not started; approval required |
| 3. Computer vision and proctoring | Any future signal collection must be transparent, privacy-reviewed, and designed for human review; no automatic accusations. | Not started; approval required |
| 4. Examination platform and real-time integration | Examination authoring and delivery, scheduling, and approved real-time workflows. | Not started; approval required |
| 5. MLOps and production readiness | Deployment automation, monitoring, model lifecycle controls, and operational hardening. | Not started; approval required |

## Phase 1 boundaries

- Registration creates student accounts only; administrator provisioning is an operator
  CLI command.
- Student and administrator pages display real account information only.
- No fabricated exam records, results, metrics, monitoring events, or model information.
- No webcam permissions, biometric capture, facial enrollment, face embeddings, or proctoring.
- Future proctoring signals must provide context for qualified human review and must not
  automatically label a student as cheating.

Work on Phase 2 starts only after explicit user approval.

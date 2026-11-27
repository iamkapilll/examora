# Examora AI roadmap

Phases 1–3 are implemented, and migration `0003_create_proctoring` is applied to Neon.
Operational identity verification remains disabled until consented real-data evaluation
and threshold calibration are complete.

| Phase | Scope | Status |
| --- | --- | --- |
| 1. Full-stack foundation | Accounts, roles, secure sessions, PostgreSQL/Alembic, responsive workspaces, API tests. | **Implemented** |
| 2. Machine learning engine | Dataset validation, OpenCV preprocessing, SFace embeddings, four classifiers, session-aware evaluation, verification, model registry, admin workspace, notebooks, and documentation. | **Implemented** (real biometric evaluation pending consented data) |
| 3. Computer vision and proctoring | Explicit-consent sampled webcam analysis, optional derived audio/browser observations, encrypted enrollment, session history, and administrator review; no automatic accusations or penalties. | **Implemented** (operational identity verification gated) |
| 4. Examination platform and real-time integration | Examination authoring and delivery, scheduling, and approved real-time workflows. | Not started; approval required |
| 5. MLOps and production readiness | Deployment automation, monitoring, model lifecycle controls, and operational hardening. | Not started; approval required |

## Phase 1 and Phase 2 boundaries

- Registration creates student accounts only; administrator provisioning is an operator
  CLI command.
- Student and administrator pages display real account information only.
- No fabricated exam records, results, metrics, monitoring events, or model information.
  ML metrics come from stored evaluation reports; unavailable metrics are labelled.
- Phase 2 does not access a live webcam. It trains and evaluates only on consented or
  clearly labelled synthetic data, keeps artifacts in ignored local directories, and
  exposes no public facial-identification endpoint.
- Future proctoring signals must provide context for qualified human review and must not
  automatically label a student as cheating.
- Real biometric evaluation remains pending until consented facial samples are available.
- Phase 3 accepts only real SFace embeddings for enrollment; it does not enable operational
  identity decisions until the evaluation and calibration gate is approved.
- Neon is at migration `0003_create_proctoring`; new deployments must apply the same
  migration before enabling the Phase 3 API.

# Examination workflow walkthrough

This walkthrough uses one existing administrator and one existing student account. The
development seed creates synthetic question content only; it does not make user accounts.

## 1. Start the app

Follow [Phase 4 setup](PHASE_4.md) to apply migrations and start the API and frontend. Sign in
as the administrator at `http://127.0.0.1:3001/login`.

## 2. Create an exam and add questions

Open `/admin/exams`, create an exam with a title, subject, schedule, duration, pass threshold,
and attempt limit. Open its detail page, create or select a question bank, author questions
with answer options, and add them to the exam with marks. Set answer release time and any
consented proctoring requirements. Publish only after the content and schedule are correct.

Alternatively, on a development database only, run the idempotent seed command from
`backend`:

```powershell
python -m app.scripts.seed_demo_exam --admin-email 'existing-admin@example.com' --assign-email 'existing-student@example.com'
```

The account emails must already exist in that same database. The command refuses unless the
application environment is development.

## 3. Assign and take the examination

In exam details, search for existing student accounts and assign them. Sign in as the student
in another browser profile and open `/exams`. The student sees only their assigned exams.
Open the exam details, review instructions and readiness requirements, then start. For an
exam requiring proctoring, the student must explicitly consent and grant the requested browser
permissions. Identity matching remains disabled.

The attempt workspace shows remaining server time, question navigation, answer save state,
and mark-for-review controls. Answers autosave with revisions. The student may reconnect and
resume an active attempt. Submitting finalizes the attempt; expiry is enforced by the server.

## 4. Monitor and grade

An administrator opens `/admin/monitoring` and selects the exam to inspect assignment,
attempt, connection, and human-reviewed proctoring observation state. The admin grading queue
at `/admin/grading` lists short/long answers that need review. Objective questions are scored
automatically. The administrator assigns marks within the available limits and may add
feedback.

## 5. Publish and review results

Open `/admin/results` to review attempt results and publish them. The student then sees the
published result at `/results`. Correct answers and explanations are revealed only after the
configured answer-release time. Analytics at `/admin/analytics` summarizes actual stored
attempts; no demo metrics are invented.

## Checklist

- Admin can create an exam, create questions, attach them, schedule, publish, and assign.
- Unassigned student cannot discover or start the exam.
- Assigned student can start, answer, refresh/reconnect, and submit or reach expiry.
- Correct answers do not appear in the attempt response.
- Objective grading is automatic and free-text grading stays pending until reviewed.
- An unpublished result is invisible to the student; a published result is scoped to its owner.
- Correct answer release follows the configured release time.
- Proctoring consent is explicit and signals remain observational.

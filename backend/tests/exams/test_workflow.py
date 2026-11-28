from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.models.examination import (
    Examination,
    ExaminationAttempt,
    ExaminationResult,
)
from app.models.proctoring import ProctoringSession
from tests.exams.helpers import create_demo_exam, sign_in_admin, sign_in_student


def _student_and_admin(client, database_session, csrf_headers):
    student_id, student_headers = sign_in_student(client, csrf_headers)
    admin, _ = sign_in_admin(client, database_session, csrf_headers)
    admin_headers = {"X-CSRF-Token": client.cookies.get("csrf_token")}
    client.post("/api/v1/auth/logout", headers=admin_headers)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    student_login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "phase4-student@example.com",
            "password": "Secure-phase4-student-password-2026",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert student_login.status_code == 200
    student_headers = {"X-CSRF-Token": client.cookies.get("csrf_token")}
    return student_id, student_headers, admin


def _admin_login(client, database, admin):
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/v1/auth/login",
        json={"email": admin.email, "password": "Secure-phase4-admin-password-2026"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    return {"X-CSRF-Token": client.cookies.get("csrf_token")}


def test_full_attempt_autosave_automatic_and_manual_grading_publication(
    client, database_session, csrf_headers
):
    student_id, student_headers, admin = _student_and_admin(client, database_session, csrf_headers)
    client.post("/api/v1/auth/logout", headers=student_headers)
    admin_headers = _admin_login(client, database_session, admin)
    exam_id, _ = create_demo_exam(client, admin_headers, student_id)

    client.post("/api/v1/auth/logout", headers=admin_headers)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    assert (
        client.post(
            "/api/v1/auth/login",
            json={
                "email": "phase4-student@example.com",
                "password": "Secure-phase4-student-password-2026",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    student_headers = {"X-CSRF-Token": client.cookies.get("csrf_token")}

    listing = client.get("/api/v1/exams?category=available")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    detail = client.get(f"/api/v1/exams/{exam_id}")
    assert detail.status_code == 200
    assert detail.json()["can_start"] is True
    started = client.post(
        f"/api/v1/exams/{exam_id}/attempts",
        json={"proctoring_ready": False},
        headers=student_headers,
    )
    assert started.status_code == 201, started.text
    attempt = started.json()
    attempt_id = attempt["id"]
    assert attempt["status"] == "in_progress"
    assert attempt["expires_at"] <= detail.json()["ends_at"]
    assert all(
        "is_correct" not in option
        for question in attempt["questions"]
        for option in question["options"]
    )
    assert all("explanation" not in question for question in attempt["questions"])

    single = next(
        question
        for question in attempt["questions"]
        if question["question_type"] == "single_choice"
    )
    correct_option = next(option for option in single["options"] if option["text"] == "Alpha")
    endpoint = f"/api/v1/attempts/{attempt_id}/answers/{single['examination_question_id']}"
    saved = client.put(
        endpoint,
        json={"answer": correct_option["id"], "client_revision": 3},
        headers=student_headers,
    )
    assert saved.status_code == 200, saved.text
    stale = client.put(
        endpoint,
        json={"answer": "invalid-stale-answer", "client_revision": 2},
        headers=student_headers,
    )
    assert stale.status_code == 200

    true_false = next(
        question for question in attempt["questions"] if question["question_type"] == "true_false"
    )
    true_option = next(option for option in true_false["options"] if option["text"] == "True")
    assert (
        client.put(
            f"/api/v1/attempts/{attempt_id}/answers/{true_false['examination_question_id']}",
            json={"answer": true_option["id"], "client_revision": 1},
            headers=student_headers,
        ).status_code
        == 200
    )
    written = next(
        question for question in attempt["questions"] if question["question_type"] == "short_answer"
    )
    assert (
        client.put(
            f"/api/v1/attempts/{attempt_id}/answers/{written['examination_question_id']}",
            json={"answer": "SQLite", "client_revision": 1},
            headers=student_headers,
        ).status_code
        == 200
    )

    recovered = client.get(f"/api/v1/attempts/{attempt_id}").json()
    assert (
        next(
            row
            for row in recovered["answers"]
            if row["examination_question_id"] == single["examination_question_id"]
        )["answer"]
        == correct_option["id"]
    )
    submitted = client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=student_headers)
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["attempt"]["status"] == "submitted"
    assert submitted.json()["result_status"] == "pending_manual"
    duplicate = client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=student_headers)
    assert duplicate.status_code == 200
    assert (
        database_session.scalar(
            select(func.count())
            .select_from(ExaminationResult)
            .where(ExaminationResult.attempt_id == UUID(attempt_id))
        )
        == 1
    )
    assert client.get("/api/v1/results").json()["total"] == 0

    admin_headers = _admin_login(client, database_session, admin)
    queue = client.get("/api/v1/admin/grading/queue")
    assert queue.status_code == 200
    assert queue.json()["total"] == 1
    grading_detail = client.get(f"/api/v1/admin/attempts/{attempt_id}").json()
    written_answer = next(
        row for row in grading_detail["answers"] if row["question_type"] == "short_answer"
    )
    manual_grade = client.post(
        f"/api/v1/admin/attempts/{attempt_id}/grade",
        json={
            "grades": [
                {
                    "answer_id": written_answer["id"],
                    "marks_awarded": 3,
                    "feedback": "Clear response.",
                }
            ]
        },
        headers=admin_headers,
    )
    assert manual_grade.status_code == 200, manual_grade.text
    assert manual_grade.json()["marks_obtained"] == 9
    published = client.post(
        f"/api/v1/admin/attempts/{attempt_id}/publish-result",
        json={"feedback": "Reviewed."},
        headers=admin_headers,
    )
    assert published.status_code == 200, published.text
    assert published.json()["publication_status"] == "published"
    admin_results = client.get("/api/v1/admin/results").json()
    result_id = admin_results["results"][0]["id"]
    assert admin_results["total"] == 1
    analytics = client.get(f"/api/v1/admin/analytics?exam_id={exam_id}").json()
    assert analytics["total_attempts"] == 1
    assert analytics["completion_rate"] == 100
    assert analytics["average_score_percent"] == 90
    assert analytics["highest_score_percent"] == 90
    assert analytics["lowest_score_percent"] == 90
    assert analytics["pass_rate"] == 100
    assert analytics["score_distribution"][9]["count"] == 1
    assert analytics["pending_manual_grading"] == 0

    client.post("/api/v1/auth/logout", headers=admin_headers)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    assert (
        client.post(
            "/api/v1/auth/login",
            json={
                "email": "phase4-student@example.com",
                "password": "Secure-phase4-student-password-2026",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    student_result = client.get(f"/api/v1/results/{result_id}")
    assert student_result.status_code == 200
    assert student_result.json()["passed"] is True
    assert student_result.json()["percentage"] == 90
    assert all("correct_answers" not in question for question in student_result.json()["questions"])
    assert all("is_correct" not in question for question in student_result.json()["questions"])


def test_assignment_isolation_schedule_attempt_limit_and_deadline_expiry(
    client, database_session, csrf_headers
):
    student_id, student_headers, admin = _student_and_admin(client, database_session, csrf_headers)
    client.post("/api/v1/auth/logout", headers=student_headers)
    admin_headers = _admin_login(client, database_session, admin)
    exam_id, _ = create_demo_exam(client, admin_headers, student_id)
    client.post("/api/v1/auth/logout", headers=admin_headers)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    other_registered = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Unassigned Student",
            "email": "phase4-unassigned@example.com",
            "password": "Secure-phase4-unassigned-password-2026",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert other_registered.status_code == 201, other_registered.text
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    other_login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "phase4-unassigned@example.com",
            "password": "Secure-phase4-unassigned-password-2026",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert other_login.status_code == 200
    other_headers = {"X-CSRF-Token": client.cookies.get("csrf_token")}
    assert client.get(f"/api/v1/exams/{exam_id}").status_code == 404
    client.post("/api/v1/auth/logout", headers=other_headers)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    student_login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "phase4-student@example.com",
            "password": "Secure-phase4-student-password-2026",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert student_login.status_code == 200
    student_headers = {"X-CSRF-Token": client.cookies.get("csrf_token")}
    started = client.post(f"/api/v1/exams/{exam_id}/attempts", json={}, headers=student_headers)
    assert started.status_code == 201
    attempt_id = started.json()["id"]
    row = database_session.get(ExaminationAttempt, UUID(attempt_id))
    row.started_at = datetime.now(UTC) - timedelta(hours=1)
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    database_session.commit()
    expired = client.get(f"/api/v1/attempts/{attempt_id}")
    assert expired.status_code == 200
    assert expired.json()["status"] == "expired"
    assert (
        client.put(
            f"/api/v1/attempts/{attempt_id}/answers/{expired.json()['questions'][0]['examination_question_id']}",
            json={"answer": "x", "client_revision": 2},
            headers=student_headers,
        ).status_code
        == 409
    )
    result = database_session.scalar(
        select(ExaminationResult).where(ExaminationResult.attempt_id == UUID(attempt_id))
    )
    assert result is not None
    assert result.publication_status == "pending_publication"
    another_start = client.post(
        f"/api/v1/exams/{exam_id}/attempts", json={}, headers=student_headers
    )
    assert another_start.status_code == 409


def test_question_validation_lifecycle_and_assignment_removal(
    client, database_session, csrf_headers
):
    student_id, student_headers, admin = _student_and_admin(client, database_session, csrf_headers)
    client.post("/api/v1/auth/logout", headers=student_headers)
    admin_headers = _admin_login(client, database_session, admin)
    now = datetime.now(UTC)
    response = client.post(
        "/api/v1/admin/exams",
        json={
            "title": "Invalid Marks Exam",
            "subject": "Math",
            "duration_minutes": 15,
            "total_marks": 5,
            "passing_marks": 6,
            "starts_at": (now - timedelta(minutes=1)).isoformat(),
            "ends_at": (now + timedelta(hours=1)).isoformat(),
        },
        headers=admin_headers,
    )
    assert response.status_code == 422
    invalid_question = client.post(
        "/api/v1/admin/question-banks",
        json={"name": "Invalid Bank", "subject": "Math"},
        headers=admin_headers,
    )
    assert invalid_question.status_code == 201
    bad = client.post(
        f"/api/v1/admin/question-banks/{invalid_question.json()['id']}/questions",
        json={
            "question_type": "single_choice",
            "question_text": "Choose one.",
            "subject": "Math",
            "marks": 1,
            "options": [{"text": "Only option", "is_correct": True}],
        },
        headers=admin_headers,
    )
    assert bad.status_code == 422
    invalid_multiple = client.post(
        f"/api/v1/admin/question-banks/{invalid_question.json()['id']}/questions",
        json={
            "question_type": "multiple_choice",
            "question_text": "Choose all that apply.",
            "subject": "Math",
            "marks": 1,
            "options": [
                {"text": "First", "is_correct": False},
                {"text": "Second", "is_correct": False},
            ],
        },
        headers=admin_headers,
    )
    assert invalid_multiple.status_code == 422
    assert "at least one correct answer" in invalid_multiple.json()["detail"][0]["msg"]
    exam_id, _ = create_demo_exam(client, admin_headers, student_id)
    removed = client.delete(
        f"/api/v1/admin/exams/{exam_id}/assignments/{student_id}", headers=admin_headers
    )
    assert removed.status_code == 204
    assert (
        client.post(f"/api/v1/admin/exams/{exam_id}/publish", headers=admin_headers).status_code
        == 409
    )


def test_exam_schedule_round_trips_nepal_local_time_as_utc(client, database_session, csrf_headers):
    _admin, admin_headers = sign_in_admin(client, database_session, csrf_headers)
    starts_at = (datetime.now(UTC) + timedelta(hours=2)).astimezone(ZoneInfo("Asia/Kathmandu"))
    ends_at = starts_at + timedelta(hours=1)
    created = client.post(
        "/api/v1/admin/exams",
        json={
            "title": "Nepal timezone regression",
            "subject": "General",
            "duration_minutes": 30,
            "total_marks": 10,
            "passing_marks": 5,
            "starts_at": starts_at.isoformat(),
            "ends_at": ends_at.isoformat(),
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    exam_id = UUID(created.json()["id"])
    persisted = database_session.get(Examination, exam_id)
    assert persisted is not None
    assert persisted.starts_at.replace(tzinfo=UTC) == starts_at.astimezone(UTC)
    assert persisted.ends_at.replace(tzinfo=UTC) == ends_at.astimezone(UTC)
    assert datetime.fromisoformat(created.json()["starts_at"]) == starts_at.astimezone(UTC)

    updated_start = starts_at + timedelta(minutes=15)
    updated = client.patch(
        f"/api/v1/admin/exams/{exam_id}",
        json={"starts_at": updated_start.isoformat()},
        headers=admin_headers,
    )
    assert updated.status_code == 200, updated.text
    assert datetime.fromisoformat(updated.json()["starts_at"]) == updated_start.astimezone(UTC)
    database_session.refresh(persisted)
    assert persisted.starts_at.replace(tzinfo=UTC) == updated_start.astimezone(UTC)


def test_publishing_requires_valid_content_and_student_state_uses_persisted_status(
    client, database_session, csrf_headers
):
    student_id, student_headers, admin = _student_and_admin(client, database_session, csrf_headers)
    client.post("/api/v1/auth/logout", headers=student_headers)
    admin_headers = _admin_login(client, database_session, admin)
    now = datetime.now(UTC)
    draft = client.post(
        "/api/v1/admin/exams",
        json={
            "title": "Blocked draft publication",
            "subject": "General",
            "duration_minutes": 30,
            "total_marks": 10,
            "passing_marks": 5,
            "starts_at": (now + timedelta(hours=1)).isoformat(),
            "ends_at": (now + timedelta(hours=2)).isoformat(),
        },
        headers=admin_headers,
    )
    assert draft.status_code == 201, draft.text
    blocked = client.post(
        f"/api/v1/admin/exams/{draft.json()['id']}/publish", headers=admin_headers
    )
    assert blocked.status_code == 422
    assert "Add at least one question" in blocked.json()["detail"]
    persisted_draft = client.get(f"/api/v1/admin/exams/{draft.json()['id']}").json()
    assert persisted_draft["stored_status"] == "draft"

    exam_id, _ = create_demo_exam(client, admin_headers, student_id)
    published = client.get(f"/api/v1/admin/exams/{exam_id}")
    assert published.status_code == 200
    assert published.json()["stored_status"] == "published"

    client.post("/api/v1/auth/logout", headers=admin_headers)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "phase4-student@example.com",
            "password": "Secure-phase4-student-password-2026",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert login.status_code == 200
    available = client.get(f"/api/v1/exams/{exam_id}")
    assert available.status_code == 200
    assert available.json()["status"] == "active"
    assert available.json()["can_start"] is True
    assert available.json()["availability_reason"] is None


def test_question_crud_supports_every_type_and_multiple_correct_options(
    client, database_session, csrf_headers
):
    _admin, admin_headers = sign_in_admin(client, database_session, csrf_headers)
    bank_response = client.post(
        "/api/v1/admin/question-banks",
        json={"name": "Question Type Regression Bank", "subject": "General"},
        headers=admin_headers,
    )
    assert bank_response.status_code == 201, bank_response.text
    bank_id = bank_response.json()["id"]
    cases = [
        (
            "single_choice",
            [
                {"text": "A", "is_correct": True},
                {"text": "B", "is_correct": False},
            ],
        ),
        (
            "multiple_choice",
            [
                {"text": "A", "is_correct": True},
                {"text": "B", "is_correct": False},
                {"text": "C", "is_correct": True},
            ],
        ),
        (
            "true_false",
            [
                {"text": "True", "is_correct": False},
                {"text": "False", "is_correct": True},
            ],
        ),
        ("short_answer", []),
        ("long_answer", []),
    ]

    created: dict[str, dict] = {}
    for question_type, options in cases:
        response = client.post(
            f"/api/v1/admin/question-banks/{bank_id}/questions",
            json={
                "question_type": question_type,
                "question_text": f"Regression question for {question_type}",
                "subject": "General",
                "marks": 2,
                "options": options,
            },
            headers=admin_headers,
        )
        assert response.status_code == 201, response.text
        created[question_type] = response.json()
        assert len(response.json()["options"]) == len(options)

    multi = created["multiple_choice"]
    assert [option["is_correct"] for option in multi["options"]] == [True, False, True]
    edited_options = [
        {"text": "Updated A", "is_correct": False},
        {"text": "Updated B", "is_correct": True},
        {"text": "Updated C", "is_correct": True},
        {"text": "Added D", "is_correct": False},
    ]
    edited = client.patch(
        f"/api/v1/admin/questions/{multi['id']}",
        json={
            "question_type": "multiple_choice",
            "question_text": "Edited multiple-answer question",
            "options": edited_options,
        },
        headers=admin_headers,
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["question_type"] == "multiple_choice"
    assert [option["text"] for option in edited.json()["options"]] == [
        "Updated A",
        "Updated B",
        "Updated C",
        "Added D",
    ]
    assert [option["is_correct"] for option in edited.json()["options"]] == [
        False,
        True,
        True,
        False,
    ]

    changed_type = client.patch(
        f"/api/v1/admin/questions/{multi['id']}",
        json={"question_type": "long_answer", "options": []},
        headers=admin_headers,
    )
    assert changed_type.status_code == 200, changed_type.text
    assert changed_type.json()["question_type"] == "long_answer"
    assert changed_type.json()["options"] == []


def test_required_proctoring_requires_consent_and_links_session_to_attempt(
    client, database_session, csrf_headers
):
    student_id, student_headers, admin = _student_and_admin(client, database_session, csrf_headers)
    client.post("/api/v1/auth/logout", headers=student_headers)
    admin_headers = _admin_login(client, database_session, admin)
    exam_id, _ = create_demo_exam(client, admin_headers, student_id, proctoring=True)
    client.post("/api/v1/auth/logout", headers=admin_headers)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    client.post(
        "/api/v1/auth/login",
        json={
            "email": "phase4-student@example.com",
            "password": "Secure-phase4-student-password-2026",
        },
        headers={"X-CSRF-Token": csrf},
    )
    headers = {"X-CSRF-Token": client.cookies.get("csrf_token")}
    denied = client.post(
        f"/api/v1/exams/{exam_id}/attempts", json={"proctoring_ready": True}, headers=headers
    )
    assert denied.status_code == 403
    consent = client.post(
        "/api/v1/proctoring/consent",
        json={"granted": True, "policy_version": "2026-11"},
        headers=headers,
    )
    assert consent.status_code == 200
    standalone = client.post("/api/v1/proctoring/sessions", json={}, headers=headers)
    assert standalone.status_code == 201, standalone.text
    standalone_session_id = standalone.json()["id"]
    created = client.post(
        f"/api/v1/exams/{exam_id}/attempts", json={"proctoring_ready": True}, headers=headers
    )
    assert created.status_code == 201, created.text
    attempt_id = created.json()["id"]
    assert created.json()["proctoring_session_id"] == standalone_session_id
    session = database_session.scalar(
        select(ProctoringSession).where(ProctoringSession.exam_attempt_id == UUID(attempt_id))
    )
    assert session is not None
    assert str(session.id) == standalone_session_id
    assert session.details["standalone_session_reused"] is True
    assert session.details["operational_verification"] is False
    observed = client.post(
        f"/api/v1/proctoring/sessions/{standalone_session_id}/events/browser",
        json={"event_type": "tab_hidden"},
        headers=headers,
    )
    assert observed.status_code == 200
    assert observed.json()["event"]["event_type"] == "tab_hidden"
    restored = client.get(f"/api/v1/attempts/{attempt_id}")
    assert restored.status_code == 200
    assert restored.json()["status"] == "in_progress"

    client.post("/api/v1/auth/logout", headers=headers)
    admin_headers = _admin_login(client, database_session, admin)
    admin_detail = client.get(f"/api/v1/admin/attempts/{attempt_id}")
    assert admin_detail.status_code == 200
    assert admin_detail.json()["proctoring_session_id"] == standalone_session_id
    assert [event["event_type"] for event in admin_detail.json()["proctoring_events"]] == [
        "tab_hidden"
    ]
    client.post("/api/v1/auth/logout", headers=admin_headers)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    client.post(
        "/api/v1/auth/login",
        json={
            "email": "phase4-student@example.com",
            "password": "Secure-phase4-student-password-2026",
        },
        headers={"X-CSRF-Token": csrf},
    )
    headers = {"X-CSRF-Token": client.cookies.get("csrf_token")}
    submitted = client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=headers)
    assert submitted.status_code == 200
    database_session.refresh(session)
    assert session.status.value == "completed"

from datetime import UTC, datetime, timedelta

from app.models.user import User, UserRole
from app.services.admin import create_admin


def sign_in_admin(client, database, csrf_headers):
    admin = create_admin(
        database,
        "Phase 4 Administrator",
        "phase4-admin@example.com",
        "Secure-phase4-admin-password-2026",
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"email": admin.email, "password": "Secure-phase4-admin-password-2026"},
        headers={"X-CSRF-Token": client.cookies.get("csrf_token")},
    )
    assert response.status_code == 200
    return admin, {"X-CSRF-Token": client.cookies.get("csrf_token")}


def sign_in_student(client, headers):
    payload = {
        "full_name": "Phase 4 Student",
        "email": "phase4-student@example.com",
        "password": "Secure-phase4-student-password-2026",
    }
    assert client.post("/api/v1/auth/register", json=payload, headers=headers).status_code == 201
    response = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
        headers=headers,
    )
    assert response.status_code == 200
    user_id = response.json()["id"]
    return user_id, {"X-CSRF-Token": client.cookies.get("csrf_token")}


def create_demo_exam(
    client, admin_headers, student_id, *, start_delta_minutes=-5, proctoring=False
):
    now = datetime.now(UTC)
    exam_body = {
        "title": "Phase 4 Integration Exam",
        "description": "A synthetic test examination.",
        "subject": "Computer Science",
        "instructions": "Read each prompt and save your answers.",
        "duration_minutes": 30,
        "total_marks": 10,
        "passing_marks": 5,
        "starts_at": (now + timedelta(minutes=start_delta_minutes)).isoformat(),
        "ends_at": (now + timedelta(hours=2)).isoformat(),
        "max_attempts": 1,
        "randomize_questions": False,
        "randomize_options": False,
        "require_proctoring": proctoring,
        "require_microphone": proctoring,
        "require_fullscreen": False,
    }
    created_exam = client.post("/api/v1/admin/exams", json=exam_body, headers=admin_headers)
    assert created_exam.status_code == 201, created_exam.text
    exam_id = created_exam.json()["id"]
    bank_response = client.post(
        "/api/v1/admin/question-banks",
        json={
            "name": "Phase 4 Test Bank",
            "subject": "Computer Science",
            "description": "Test fixtures",
        },
        headers=admin_headers,
    )
    assert bank_response.status_code == 201, bank_response.text
    bank_id = bank_response.json()["id"]
    questions = [
        {
            "question_type": "single_choice",
            "question_text": "Which option is correct?",
            "subject": "Computer Science",
            "difficulty": "easy",
            "marks": 4,
            "explanation": "The first option is the answer.",
            "options": [
                {"text": "Alpha", "is_correct": True},
                {"text": "Beta", "is_correct": False},
            ],
        },
        {
            "question_type": "true_false",
            "question_text": "A test fixture can be synthetic.",
            "subject": "Computer Science",
            "difficulty": "easy",
            "marks": 2,
            "explanation": "Fixtures are synthetic.",
            "options": [
                {"text": "True", "is_correct": True},
                {"text": "False", "is_correct": False},
            ],
        },
        {
            "question_type": "short_answer",
            "question_text": "Name the database used by the tests.",
            "subject": "Computer Science",
            "difficulty": "medium",
            "marks": 4,
            "explanation": "SQLite is used for isolated tests.",
            "options": [],
        },
    ]
    question_ids = []
    for question in questions:
        response = client.post(
            f"/api/v1/admin/question-banks/{bank_id}/questions",
            json=question,
            headers=admin_headers,
        )
        assert response.status_code == 201, response.text
        question_ids.append(response.json()["id"])
    selected = client.put(
        f"/api/v1/admin/exams/{exam_id}/questions",
        json={"questions": [{"question_id": item} for item in question_ids]},
        headers=admin_headers,
    )
    assert selected.status_code == 200, selected.text
    assigned = client.post(
        f"/api/v1/admin/exams/{exam_id}/assignments",
        json={"student_ids": [student_id]},
        headers=admin_headers,
    )
    assert assigned.status_code == 200, assigned.text
    published = client.post(f"/api/v1/admin/exams/{exam_id}/publish", headers=admin_headers)
    assert published.status_code == 200, published.text
    return exam_id, question_ids


def create_unassigned_student(database, email="phase4-other@example.com"):
    student = User(
        full_name="Another Student",
        email=email,
        hashed_password="not-used-by-test",
        role=UserRole.STUDENT,
        is_active=True,
    )
    database.add(student)
    database.commit()
    return student

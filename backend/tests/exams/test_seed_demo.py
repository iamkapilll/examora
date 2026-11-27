from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.models.examination import (
    Examination,
    ExaminationAssignment,
    ExaminationQuestion,
    Question,
    QuestionBank,
)
from app.scripts import seed_demo_exam
from app.services.admin import create_admin
from tests.exams.helpers import sign_in_student


def test_development_seed_is_idempotent_and_assigns_existing_student(
    client, database_session, csrf_headers, monkeypatch
):
    student_id, _ = sign_in_student(client, csrf_headers)
    admin = create_admin(
        database_session,
        "Seed Test Administrator",
        "phase4-seed-admin@example.com",
        "Secure-phase4-seed-admin-password-2026",
    )
    monkeypatch.setattr(
        seed_demo_exam, "get_settings", lambda: SimpleNamespace(app_env="development")
    )
    monkeypatch.setattr(
        seed_demo_exam,
        "SessionLocal",
        sessionmaker(bind=database_session.get_bind(), autoflush=False, autocommit=False),
    )

    first = seed_demo_exam.seed_demo_exam(admin.email, ["phase4-student@example.com"])
    second = seed_demo_exam.seed_demo_exam(admin.email, ["phase4-student@example.com"])
    assert first["examination_id"] == second["examination_id"]
    assert second["status"] == "published"
    assert database_session.scalar(select(func.count()).select_from(Examination)) == 1
    assert database_session.scalar(select(func.count()).select_from(QuestionBank)) == 1
    assert database_session.scalar(select(func.count()).select_from(Question)) == 3
    assert database_session.scalar(select(func.count()).select_from(ExaminationQuestion)) == 3
    assignment = database_session.scalar(
        select(ExaminationAssignment).where(
                ExaminationAssignment.student_id == UUID(str(student_id)),
            ExaminationAssignment.examination_id == UUID(str(first["examination_id"])),
        )
    )
    assert assignment is not None


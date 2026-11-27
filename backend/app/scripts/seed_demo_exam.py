"""Seed a synthetic Phase 4 exam in a development database only."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.exams.catalog import (
    assign_students,
    create_examination,
    create_question,
    create_question_bank,
    get_examination,
    replace_exam_questions,
    transition_examination,
    update_examination,
)
from app.models.examination import (
    Difficulty,
    Examination,
    ExaminationAttempt,
    ExamStatus,
    Question,
    QuestionBank,
    QuestionType,
)
from app.models.user import User, UserRole
from app.schemas.examination import (
    BulkAssignmentRequest,
    ExaminationCreate,
    ExaminationUpdate,
    ExamQuestionSelection,
    QuestionBankCreate,
    QuestionCreate,
    QuestionOptionInput,
    ReplaceExamQuestions,
)

DEMO_TITLE = "Examora Phase 4 Demonstration"
DEMO_BANK_NAME = "Examora Phase 4 Demonstration Bank"


def _demo_questions() -> list[QuestionCreate]:
    return [
        QuestionCreate(
            question_type=QuestionType.SINGLE_CHOICE,
            question_text="Which structure stores key–value pairs in Python?",
            subject="Computer Science",
            difficulty=Difficulty.EASY,
            marks=4,
            explanation="A dictionary stores key–value pairs.",
            options=[
                QuestionOptionInput(text="Dictionary", is_correct=True),
                QuestionOptionInput(text="List", is_correct=False),
                QuestionOptionInput(text="Tuple", is_correct=False),
            ],
        ),
        QuestionCreate(
            question_type=QuestionType.TRUE_FALSE,
            question_text="A database index can speed up selected lookups.",
            subject="Computer Science",
            difficulty=Difficulty.EASY,
            marks=2,
            explanation="An index can improve reads for indexed query patterns.",
            options=[
                QuestionOptionInput(text="True", is_correct=True),
                QuestionOptionInput(text="False", is_correct=False),
            ],
        ),
        QuestionCreate(
            question_type=QuestionType.SHORT_ANSWER,
            question_text="In one sentence, describe why a transaction is useful.",
            subject="Computer Science",
            difficulty=Difficulty.MEDIUM,
            marks=4,
            explanation="Transactions make a group of related changes atomic.",
            options=[],
        ),
    ]


def seed_demo_exam(admin_email: str, assign_emails: list[str]) -> dict[str, object]:
    settings = get_settings()
    if settings.app_env != "development":
        raise RuntimeError("The demonstration seed is allowed only when APP_ENV=development.")

    database = SessionLocal()
    try:
        admin = database.scalar(
            select(User).where(
                User.email == admin_email,
                User.role == UserRole.ADMIN,
                User.is_active.is_(True),
            )
        )
        if admin is None:
            raise RuntimeError("No active administrator exists for --admin-email.")

        bank = database.scalar(
            select(QuestionBank).where(
                QuestionBank.created_by == admin.id, QuestionBank.name == DEMO_BANK_NAME
            )
        )
        if bank is None:
            bank = create_question_bank(
                database,
                admin,
                QuestionBankCreate(
                    name=DEMO_BANK_NAME,
                    subject="Computer Science",
                    description="Synthetic questions for local Phase 4 workflow checks.",
                ),
            )

        questions: list[Question] = []
        for payload in _demo_questions():
            question = database.scalar(
                select(Question).where(
                    Question.bank_id == bank.id,
                    Question.question_text == payload.question_text,
                )
            )
            if question is None:
                question = create_question(database, admin, bank.id, payload)
            questions.append(question)

        exam = database.scalar(
            select(Examination).where(
                Examination.created_by == admin.id,
                Examination.title == DEMO_TITLE,
            )
        )
        now = datetime.now(UTC)
        if exam is None:
            exam = create_examination(
                database,
                admin,
                ExaminationCreate(
                    title=DEMO_TITLE,
                    description=(
                        "A synthetic examination for a local end-to-end workflow demonstration."
                    ),
                    subject="Computer Science",
                    instructions=(
                        "Choose the best answer for objective questions. Written answers are "
                        "reviewed by an administrator. Your timer is controlled by the server."
                    ),
                    duration_minutes=30,
                    total_marks=10,
                    passing_marks=6,
                    starts_at=now - timedelta(minutes=5),
                    ends_at=now + timedelta(days=1),
                    max_attempts=1,
                    randomize_questions=False,
                    randomize_options=False,
                    require_proctoring=False,
                    require_microphone=False,
                    require_fullscreen=False,
                    answer_release_at=now + timedelta(days=1),
                ),
            )
        else:
            has_attempts = (
                database.scalar(
                    select(ExaminationAttempt.id)
                    .where(ExaminationAttempt.examination_id == exam.id)
                    .limit(1)
                )
                is not None
            )
            if not has_attempts and exam.status in {ExamStatus.DRAFT, ExamStatus.PUBLISHED}:
                exam = update_examination(
                    database,
                    exam.id,
                    ExaminationUpdate(
                        starts_at=now - timedelta(minutes=5),
                        ends_at=now + timedelta(days=1),
                        answer_release_at=now + timedelta(days=1),
                    ),
                )

        if exam.status == ExamStatus.ARCHIVED or exam.status == ExamStatus.COMPLETED:
            raise RuntimeError(
                "The existing demonstration examination is complete or archived; "
                "the seed will preserve it without reopening its history."
            )

        if exam.status == ExamStatus.DRAFT:
            replace_exam_questions(
                database,
                admin.id,
                exam.id,
                ReplaceExamQuestions(
                    questions=[ExamQuestionSelection(question_id=row.id) for row in questions]
                ),
            )
            exam = get_examination(database, exam.id)

        if exam.status == ExamStatus.DRAFT:
            exam = transition_examination(database, exam.id, ExamStatus.PUBLISHED)

        assigned_count = 0
        if assign_emails:
            students = list(
                database.scalars(
                    select(User).where(
                        User.email.in_(assign_emails),
                        User.role == UserRole.STUDENT,
                        User.is_active.is_(True),
                    )
                )
            )
            student_ids = {student.id for student in students}
            unknown = sorted(set(assign_emails) - {student.email for student in students})
            if unknown:
                raise RuntimeError(
                    "These email addresses are not active student accounts: " + ", ".join(unknown)
                )
            if student_ids:
                summary = assign_students(
                    database,
                    admin,
                    exam.id,
                    BulkAssignmentRequest(student_ids=sorted(student_ids, key=str)),
                )
                assigned_count = summary["created"] + summary["reactivated"] + summary["unchanged"]

        return {
            "examination_id": str(exam.id),
            "title": exam.title,
            "status": str(exam.status),
            "question_count": len(questions),
            "assigned_accounts_requested": len(assign_emails),
            "assignments_processed": assigned_count,
            "ends_at": exam.ends_at.isoformat(),
        }
    except Exception:
        database.rollback()
        raise
    finally:
        database.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--admin-email", required=True, help="Email of an existing administrator.")
    parser.add_argument(
        "--assign-email",
        action="append",
        default=[],
        help="Assign to an existing active student. Repeat to assign multiple students.",
    )
    args = parser.parse_args(argv)
    try:
        result = seed_demo_exam(args.admin_email, args.assign_email)
    except Exception as error:
        print(f"Seed failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


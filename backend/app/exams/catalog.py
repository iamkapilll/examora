"""Administrator catalog, lifecycle, and student-assignment operations."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.exams.errors import ExaminationError
from app.models.examination import (
    AssignmentStatus,
    AttemptStatus,
    Examination,
    ExaminationAssignment,
    ExaminationAttempt,
    ExaminationQuestion,
    ExamStatus,
    Question,
    QuestionBank,
    QuestionOption,
)
from app.models.user import User, UserRole
from app.schemas.examination import (
    BulkAssignmentRequest,
    ExaminationCreate,
    ExaminationUpdate,
    QuestionBankCreate,
    QuestionCreate,
    QuestionPatch,
    ReplaceExamQuestions,
)


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def money(value: Any) -> float:
    return round(float(value or 0), 2)


def effective_status(exam: Examination, now: datetime | None = None) -> str:
    current = as_utc(now or utcnow())
    start = as_utc(exam.starts_at)
    end = as_utc(exam.ends_at)
    if exam.status == ExamStatus.PUBLISHED and start and end:
        if current < start:
            return ExamStatus.PUBLISHED
        if current < end:
            return ExamStatus.ACTIVE
        return ExamStatus.COMPLETED
    if exam.status == ExamStatus.ACTIVE and end and current >= end:
        return ExamStatus.COMPLETED
    return str(exam.status)


def update_exam_lifecycle(database: Session) -> int:
    now = utcnow()
    published = list(database.scalars(select(Examination).where(Examination.status == "published")))
    changed = 0
    for exam in published:
        if as_utc(exam.starts_at) <= now < as_utc(exam.ends_at):
            exam.status = ExamStatus.ACTIVE
            changed += 1
        elif now >= as_utc(exam.ends_at):
            exam.status = ExamStatus.COMPLETED
            changed += 1
    active = list(database.scalars(select(Examination).where(Examination.status == "active")))
    for exam in active:
        if now >= as_utc(exam.ends_at):
            exam.status = ExamStatus.COMPLETED
            changed += 1
    if changed:
        database.commit()
    return changed


def _exam_or_404(database: Session, exam_id: UUID) -> Examination:
    exam = database.get(Examination, exam_id)
    if exam is None:
        raise ExaminationError(404, "Examination not found.")
    return exam


def _assert_no_attempts(database: Session, exam_id: UUID) -> None:
    has_attempts = database.scalar(
        select(ExaminationAttempt.id).where(ExaminationAttempt.examination_id == exam_id).limit(1)
    )
    if has_attempts:
        raise ExaminationError(
            409, "This examination has attempt history and cannot be structurally changed."
        )


def create_examination(database: Session, admin: User, payload: ExaminationCreate) -> Examination:
    values = payload.model_dump()
    for key in ("starts_at", "ends_at", "answer_release_at"):
        values[key] = as_utc(values[key])
    exam = Examination(created_by=admin.id, status=ExamStatus.DRAFT, **values)
    database.add(exam)
    database.commit()
    database.refresh(exam)
    return exam


def update_examination(database: Session, exam_id: UUID, payload: ExaminationUpdate) -> Examination:
    exam = _exam_or_404(database, exam_id)
    _assert_no_attempts(database, exam.id)
    if exam.status not in {ExamStatus.DRAFT, ExamStatus.PUBLISHED}:
        raise ExaminationError(
            409, "Only draft or not-yet-started published examinations can be edited."
        )
    updates = payload.model_dump(exclude_unset=True)
    values = {
        key: value if value is not None else getattr(exam, key) for key, value in updates.items()
    }
    values = {**{key: getattr(exam, key) for key in ExaminationCreate.model_fields}, **values}
    for key in ("starts_at", "ends_at", "answer_release_at"):
        values[key] = as_utc(values[key])
    try:
        valid = ExaminationCreate.model_validate(values)
    except Exception as error:
        raise ExaminationError(422, str(error)) from error
    normalized = valid.model_dump()
    for key in ("starts_at", "ends_at", "answer_release_at"):
        normalized[key] = as_utc(normalized[key])
    for key, value in normalized.items():
        setattr(exam, key, value)
    if exam.status == ExamStatus.PUBLISHED:
        _snapshot_questions(database, exam)
    database.commit()
    database.refresh(exam)
    return exam


def delete_or_archive_examination(
    database: Session, exam_id: UUID
) -> tuple[str, Examination | None]:
    exam = _exam_or_404(database, exam_id)
    attempt_count = int(
        database.scalar(
            select(func.count())
            .select_from(ExaminationAttempt)
            .where(ExaminationAttempt.examination_id == exam.id)
        )
        or 0
    )
    if attempt_count:
        if database.scalar(
            select(ExaminationAttempt.id)
            .where(
                ExaminationAttempt.examination_id == exam.id,
                ExaminationAttempt.status == AttemptStatus.IN_PROGRESS,
            )
            .limit(1)
        ):
            raise ExaminationError(409, "An examination with an active attempt cannot be archived.")
        exam.status = ExamStatus.ARCHIVED
        database.commit()
        database.refresh(exam)
        return "archived", exam
    if exam.status not in {ExamStatus.DRAFT, ExamStatus.PUBLISHED}:
        raise ExaminationError(409, "Only draft or not-yet-started examinations can be deleted.")
    database.delete(exam)
    database.commit()
    return "deleted", None


def list_examinations(
    database: Session,
    *,
    status: str | None,
    subject: str | None,
    query: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Examination], int]:
    select_query = select(Examination)
    count_query = select(func.count()).select_from(Examination)
    predicates = []
    if status:
        predicates.append(Examination.status == status)
    if subject:
        predicates.append(Examination.subject.ilike(f"%{subject}%"))
    if query:
        predicates.append(Examination.title.ilike(f"%{query}%"))
    if predicates:
        select_query = select_query.where(*predicates)
        count_query = count_query.where(*predicates)
    total = int(database.scalar(count_query) or 0)
    rows = list(
        database.scalars(
            select_query.order_by(Examination.created_at.desc()).offset(offset).limit(limit)
        )
    )
    return rows, total


def get_examination(database: Session, exam_id: UUID) -> Examination:
    return _exam_or_404(database, exam_id)


def _question_snapshot(database: Session, question: Question, marks: float) -> dict[str, Any]:
    options = list(
        database.scalars(
            select(QuestionOption)
            .where(QuestionOption.question_id == question.id)
            .order_by(QuestionOption.position)
        )
    )
    return {
        "question_id": str(question.id),
        "question_type": question.question_type,
        "question_text": question.question_text,
        "subject": question.subject,
        "difficulty": question.difficulty,
        "marks": money(marks),
        "explanation": question.explanation,
        "options": [
            {
                "id": str(option.id),
                "text": option.option_text,
                "is_correct": option.is_correct,
                "position": option.position,
            }
            for option in options
        ],
    }


def _snapshot_questions(database: Session, exam: Examination) -> list[ExaminationQuestion]:
    links = list(
        database.scalars(
            select(ExaminationQuestion)
            .where(ExaminationQuestion.examination_id == exam.id)
            .order_by(ExaminationQuestion.position)
        )
    )
    for link in links:
        question = database.get(Question, link.question_id)
        if question is None or not question.is_active:
            raise ExaminationError(
                409, "Every examination question must be active before publication."
            )
        link.question_snapshot = _question_snapshot(database, question, link.marks)
    return links


def transition_examination(database: Session, exam_id: UUID, target: ExamStatus) -> Examination:
    exam = _exam_or_404(database, exam_id)
    current = ExamStatus(exam.status)
    if target == ExamStatus.PUBLISHED:
        if current != ExamStatus.DRAFT:
            raise ExaminationError(409, "Only a draft examination can be published.")
        links = _snapshot_questions(database, exam)
        if not links:
            raise ExaminationError(422, "Add at least one question before publishing.")
        question_total = sum(money(link.marks) for link in links)
        if abs(question_total - money(exam.total_marks)) > 0.01:
            raise ExaminationError(422, "Question marks must add up to the examination total.")
        if as_utc(exam.ends_at) <= utcnow():
            raise ExaminationError(422, "The examination end time must be in the future.")
        exam.status = ExamStatus.PUBLISHED
    elif target == ExamStatus.COMPLETED:
        if current not in {ExamStatus.PUBLISHED, ExamStatus.ACTIVE}:
            raise ExaminationError(409, "Only a published or active examination can be completed.")
        if as_utc(exam.ends_at) > utcnow() and database.scalar(
            select(ExaminationAttempt.id)
            .where(
                ExaminationAttempt.examination_id == exam.id,
                ExaminationAttempt.status == AttemptStatus.IN_PROGRESS,
            )
            .limit(1)
        ):
            raise ExaminationError(
                409, "Active student attempts must finish before early completion."
            )
        exam.status = ExamStatus.COMPLETED
    elif target == ExamStatus.ARCHIVED:
        if current not in {ExamStatus.DRAFT, ExamStatus.PUBLISHED, ExamStatus.COMPLETED}:
            raise ExaminationError(409, "An active examination cannot be archived.")
        if database.scalar(
            select(ExaminationAttempt.id)
            .where(
                ExaminationAttempt.examination_id == exam.id,
                ExaminationAttempt.status == AttemptStatus.IN_PROGRESS,
            )
            .limit(1)
        ):
            raise ExaminationError(409, "An examination with an active attempt cannot be archived.")
        exam.status = ExamStatus.ARCHIVED
    else:
        raise ExaminationError(422, "Unsupported examination status transition.")
    database.commit()
    database.refresh(exam)
    return exam


def list_question_banks(
    database: Session,
    *,
    admin_id: UUID,
    query: str | None,
    subject: str | None,
    limit: int,
    offset: int,
) -> tuple[list[QuestionBank], int]:
    base = select(QuestionBank).where(QuestionBank.created_by == admin_id)
    count = (
        select(func.count()).select_from(QuestionBank).where(QuestionBank.created_by == admin_id)
    )
    if query:
        base = base.where(QuestionBank.name.ilike(f"%{query}%"))
        count = count.where(QuestionBank.name.ilike(f"%{query}%"))
    if subject:
        base = base.where(QuestionBank.subject.ilike(f"%{subject}%"))
        count = count.where(QuestionBank.subject.ilike(f"%{subject}%"))
    return list(
        database.scalars(base.order_by(QuestionBank.name).offset(offset).limit(limit))
    ), int(database.scalar(count) or 0)


def create_question_bank(
    database: Session, admin: User, payload: QuestionBankCreate
) -> QuestionBank:
    bank = QuestionBank(created_by=admin.id, **payload.model_dump())
    database.add(bank)
    try:
        database.commit()
    except IntegrityError as error:
        database.rollback()
        raise ExaminationError(409, "A question bank with this name already exists.") from error
    database.refresh(bank)
    return bank


def _bank_or_404(database: Session, bank_id: UUID, admin_id: UUID) -> QuestionBank:
    bank = database.scalar(
        select(QuestionBank).where(QuestionBank.id == bank_id, QuestionBank.created_by == admin_id)
    )
    if bank is None:
        raise ExaminationError(404, "Question bank not found.")
    return bank


def _write_options(database: Session, question: Question, payload: QuestionCreate) -> None:
    for option in database.scalars(
        select(QuestionOption).where(QuestionOption.question_id == question.id)
    ):
        database.delete(option)
    database.flush()
    for position, option in enumerate(payload.options):
        database.add(
            QuestionOption(
                question_id=question.id,
                option_text=option.text.strip(),
                position=position,
                is_correct=option.is_correct,
            )
        )


def create_question(
    database: Session, admin: User, bank_id: UUID, payload: QuestionCreate
) -> Question:
    bank = _bank_or_404(database, bank_id, admin.id)
    question = Question(
        bank_id=bank.id,
        question_type=payload.question_type.value,
        question_text=payload.question_text.strip(),
        subject=payload.subject.strip(),
        difficulty=payload.difficulty.value,
        marks=payload.marks,
        explanation=payload.explanation.strip(),
    )
    database.add(question)
    database.flush()
    _write_options(database, question, payload)
    database.commit()
    database.refresh(question)
    return question


def list_questions(
    database: Session,
    *,
    admin_id: UUID,
    bank_id: UUID | None,
    query: str | None,
    subject: str | None,
    question_type: str | None,
    difficulty: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Question], int]:
    base = select(Question).join(QuestionBank).where(QuestionBank.created_by == admin_id)
    count = (
        select(func.count())
        .select_from(Question)
        .join(QuestionBank)
        .where(QuestionBank.created_by == admin_id)
    )
    if bank_id:
        base = base.where(Question.bank_id == bank_id)
        count = count.where(Question.bank_id == bank_id)
    if query:
        base = base.where(Question.question_text.ilike(f"%{query}%"))
        count = count.where(Question.question_text.ilike(f"%{query}%"))
    if subject:
        base = base.where(Question.subject.ilike(f"%{subject}%"))
        count = count.where(Question.subject.ilike(f"%{subject}%"))
    if question_type:
        base = base.where(Question.question_type == question_type)
        count = count.where(Question.question_type == question_type)
    if difficulty:
        base = base.where(Question.difficulty == difficulty)
        count = count.where(Question.difficulty == difficulty)
    rows = list(
        database.scalars(base.order_by(Question.created_at.desc()).offset(offset).limit(limit))
    )
    return rows, int(database.scalar(count) or 0)


def update_question(
    database: Session, admin_id: UUID, question_id: UUID, patch: QuestionPatch
) -> Question:
    question = database.scalar(
        select(Question)
        .join(QuestionBank)
        .where(Question.id == question_id, QuestionBank.created_by == admin_id)
    )
    if question is None:
        raise ExaminationError(404, "Question not found.")
    in_published_exam = database.scalar(
        select(ExaminationQuestion.id)
        .join(Examination, Examination.id == ExaminationQuestion.examination_id)
        .where(
            ExaminationQuestion.question_id == question.id, Examination.status != ExamStatus.DRAFT
        )
        .limit(1)
    )
    if in_published_exam:
        raise ExaminationError(
            409, "Remove the question from published examinations before editing it."
        )
    updates = patch.model_dump(exclude_unset=True)
    options = updates.pop("options", None)
    values = {
        "question_type": updates.get("question_type") or question.question_type,
        "question_text": updates.get("question_text", question.question_text),
        "subject": updates.get("subject", question.subject),
        "difficulty": updates.get("difficulty", question.difficulty),
        "marks": updates.get("marks", money(question.marks)),
        "explanation": updates.get("explanation", question.explanation),
        "options": options
        if options is not None
        else [
            {"text": option.option_text, "is_correct": option.is_correct}
            for option in database.scalars(
                select(QuestionOption).where(QuestionOption.question_id == question.id)
            )
        ],
    }
    try:
        valid = QuestionCreate.model_validate(values)
    except Exception as error:
        raise ExaminationError(422, str(error)) from error
    question.question_type = valid.question_type.value
    for key in ("question_text", "subject", "difficulty", "marks", "explanation"):
        setattr(
            question, key, getattr(valid, key).value if key == "difficulty" else getattr(valid, key)
        )
    if options is not None:
        _write_options(database, question, valid)
    database.commit()
    database.refresh(question)
    return question


def delete_question(database: Session, admin_id: UUID, question_id: UUID) -> None:
    question = database.scalar(
        select(Question)
        .join(QuestionBank)
        .where(Question.id == question_id, QuestionBank.created_by == admin_id)
    )
    if question is None:
        raise ExaminationError(404, "Question not found.")
    if database.scalar(
        select(ExaminationQuestion.id)
        .where(ExaminationQuestion.question_id == question.id)
        .limit(1)
    ):
        raise ExaminationError(409, "Remove this question from examinations before deleting it.")
    database.delete(question)
    database.commit()


def replace_exam_questions(
    database: Session, admin_id: UUID, exam_id: UUID, payload: ReplaceExamQuestions
) -> list[ExaminationQuestion]:
    exam = _exam_or_404(database, exam_id)
    if exam.status not in {ExamStatus.DRAFT, ExamStatus.PUBLISHED}:
        raise ExaminationError(409, "Questions cannot be changed after the examination starts.")
    _assert_no_attempts(database, exam.id)
    question_ids = [item.question_id for item in payload.questions]
    if len(set(question_ids)) != len(question_ids):
        raise ExaminationError(422, "An examination cannot contain the same question twice.")
    selected: list[tuple[Question, float]] = []
    for item in payload.questions:
        question = database.scalar(
            select(Question)
            .join(QuestionBank, QuestionBank.id == Question.bank_id)
            .where(
                Question.id == item.question_id,
                QuestionBank.created_by == admin_id,
                Question.is_active.is_(True),
            )
        )
        if question is None:
            raise ExaminationError(
                404, "One or more active questions were not found in your question banks."
            )
        selected.append((question, item.marks if item.marks is not None else money(question.marks)))
    question_total = sum(marks for _, marks in selected)
    if question_total > money(exam.total_marks) + 0.01:
        raise ExaminationError(422, "Question marks cannot exceed the examination total.")
    for link in database.scalars(
        select(ExaminationQuestion).where(ExaminationQuestion.examination_id == exam.id)
    ):
        database.delete(link)
    database.flush()
    links = []
    for position, (question, marks) in enumerate(selected):
        link = ExaminationQuestion(
            examination_id=exam.id, question_id=question.id, position=position, marks=marks
        )
        database.add(link)
        links.append(link)
    if exam.status == ExamStatus.PUBLISHED:
        for link, (question, marks) in zip(links, selected, strict=True):
            link.question_snapshot = _question_snapshot(database, question, marks)
    database.commit()
    return links


def assign_students(
    database: Session, admin: User, exam_id: UUID, payload: BulkAssignmentRequest
) -> dict[str, int]:
    exam = _exam_or_404(database, exam_id)
    if exam.status not in {ExamStatus.DRAFT, ExamStatus.PUBLISHED, ExamStatus.ACTIVE}:
        raise ExaminationError(
            409, "Students cannot be assigned to a completed or archived examination."
        )
    students = list(database.scalars(select(User).where(User.id.in_(payload.student_ids))))
    by_id = {student.id: student for student in students}
    if len(by_id) != len(payload.student_ids) or any(
        student.role != UserRole.STUDENT or not student.is_active for student in students
    ):
        raise ExaminationError(422, "Every selected account must be an active student.")
    created = reactivated = unchanged = 0
    try:
        for student_id in payload.student_ids:
            assignment = database.scalar(
                select(ExaminationAssignment).where(
                    ExaminationAssignment.examination_id == exam.id,
                    ExaminationAssignment.student_id == student_id,
                )
            )
            if assignment is None:
                database.add(
                    ExaminationAssignment(
                        examination_id=exam.id,
                        student_id=student_id,
                        assigned_by=admin.id,
                        status=AssignmentStatus.ASSIGNED,
                    )
                )
                created += 1
            elif assignment.status == AssignmentStatus.REVOKED:
                assignment.status = AssignmentStatus.ASSIGNED
                assignment.assigned_by = admin.id
                assignment.assigned_at = utcnow()
                assignment.revoked_at = None
                reactivated += 1
            else:
                unchanged += 1
        database.commit()
    except IntegrityError as error:
        database.rollback()
        raise ExaminationError(
            409, "Assignment changed concurrently. Refresh and try again."
        ) from error
    return {"created": created, "reactivated": reactivated, "unchanged": unchanged}


def list_assignments(
    database: Session,
    exam_id: UUID,
    *,
    query: str | None,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[tuple[User, ExaminationAssignment, str | None]], int]:
    _exam_or_404(database, exam_id)
    base = (
        select(User, ExaminationAssignment)
        .join(ExaminationAssignment, ExaminationAssignment.student_id == User.id)
        .where(ExaminationAssignment.examination_id == exam_id)
    )
    count = (
        select(func.count())
        .select_from(ExaminationAssignment)
        .where(ExaminationAssignment.examination_id == exam_id)
    )
    if query:
        match = f"%{query}%"
        base = base.where((User.full_name.ilike(match)) | (User.email.ilike(match)))
        count = count.join(User, User.id == ExaminationAssignment.student_id).where(
            (User.full_name.ilike(match)) | (User.email.ilike(match))
        )
    if status:
        base = base.where(ExaminationAssignment.status == status)
        count = count.where(ExaminationAssignment.status == status)
    total = int(database.scalar(count) or 0)
    rows = database.execute(base.order_by(User.full_name).offset(offset).limit(limit)).all()
    summaries = []
    for student, assignment in rows:
        latest = database.scalar(
            select(ExaminationAttempt.status)
            .where(
                ExaminationAttempt.examination_id == exam_id,
                ExaminationAttempt.student_id == student.id,
            )
            .order_by(ExaminationAttempt.attempt_number.desc())
            .limit(1)
        )
        summaries.append((student, assignment, str(latest) if latest else None))
    return summaries, total


def revoke_assignment(database: Session, exam_id: UUID, student_id: UUID) -> None:
    assignment = database.scalar(
        select(ExaminationAssignment).where(
            ExaminationAssignment.examination_id == exam_id,
            ExaminationAssignment.student_id == student_id,
        )
    )
    if assignment is None:
        raise ExaminationError(404, "Assignment not found.")
    if assignment.status == AssignmentStatus.REVOKED:
        return
    if database.scalar(
        select(ExaminationAttempt.id)
        .where(
            ExaminationAttempt.assignment_id == assignment.id,
            ExaminationAttempt.status == AttemptStatus.IN_PROGRESS,
        )
        .limit(1)
    ):
        raise ExaminationError(409, "An assignment with an active attempt cannot be removed.")
    assignment.status = AssignmentStatus.REVOKED
    assignment.revoked_at = utcnow()
    database.commit()


def search_students(
    database: Session,
    *,
    exam_id: UUID | None,
    query: str | None,
    active: bool | None,
    limit: int,
    offset: int,
) -> tuple[list[tuple[User, bool, str | None, str | None]], int]:
    base = select(User).where(User.role == UserRole.STUDENT)
    count = select(func.count()).select_from(User).where(User.role == UserRole.STUDENT)
    if query:
        match = f"%{query}%"
        predicate = (User.full_name.ilike(match)) | (User.email.ilike(match))
        base, count = base.where(predicate), count.where(predicate)
    if active is not None:
        base, count = (
            base.where(User.is_active.is_(active)),
            count.where(User.is_active.is_(active)),
        )
    total = int(database.scalar(count) or 0)
    users = list(database.scalars(base.order_by(User.full_name).offset(offset).limit(limit)))
    summaries = []
    for user in users:
        assignment = None
        latest = None
        if exam_id:
            assignment = database.scalar(
                select(ExaminationAssignment).where(
                    ExaminationAssignment.examination_id == exam_id,
                    ExaminationAssignment.student_id == user.id,
                )
            )
            latest = database.scalar(
                select(ExaminationAttempt.status)
                .where(
                    ExaminationAttempt.examination_id == exam_id,
                    ExaminationAttempt.student_id == user.id,
                )
                .order_by(ExaminationAttempt.attempt_number.desc())
                .limit(1)
            )
        summaries.append(
            (
                user,
                bool(assignment and assignment.status == AssignmentStatus.ASSIGNED),
                str(assignment.status) if assignment else None,
                str(latest) if latest else None,
            )
        )
    return summaries, total

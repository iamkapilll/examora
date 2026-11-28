"""Server-authoritative attempt, autosave, submission, grading, and result services."""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.exams.catalog import as_utc, money, utcnow
from app.exams.errors import ExaminationError
from app.models.examination import (
    AssignmentStatus,
    AttemptStatus,
    Examination,
    ExaminationAssignment,
    ExaminationAttempt,
    ExaminationQuestion,
    ExaminationResult,
    ExamStatus,
    GradeRecord,
    GradingStatus,
    PublicationStatus,
    QuestionType,
    StudentAnswer,
)
from app.models.proctoring import FaceEnrollment, ProctoringSession, SessionStatus
from app.models.user import User
from app.proctoring.config import get_proctoring_settings
from app.proctoring.enrollment import has_active_consent
from app.schemas.examination import AnswerSaveRequest, ManualGradingRequest


def _exam_questions(database: Session, exam_id: UUID) -> list[ExaminationQuestion]:
    return list(
        database.scalars(
            select(ExaminationQuestion)
            .where(ExaminationQuestion.examination_id == exam_id)
            .order_by(ExaminationQuestion.position)
        )
    )


def _attempt_or_404(database: Session, attempt_id: UUID, student_id: UUID) -> ExaminationAttempt:
    attempt = database.scalar(
        select(ExaminationAttempt).where(
            ExaminationAttempt.id == attempt_id,
            ExaminationAttempt.student_id == student_id,
        )
    )
    if attempt is None:
        raise ExaminationError(404, "Examination attempt not found.")
    return attempt


def _assignment_for(database: Session, exam_id: UUID, student_id: UUID) -> ExaminationAssignment:
    assignment = database.scalar(
        select(ExaminationAssignment).where(
            ExaminationAssignment.examination_id == exam_id,
            ExaminationAssignment.student_id == student_id,
            ExaminationAssignment.status == AssignmentStatus.ASSIGNED,
        )
    )
    if assignment is None:
        raise ExaminationError(404, "Examination assignment not found.")
    return assignment


def _answer_count(database: Session, attempt_id: UUID) -> int:
    return int(
        database.scalar(
            select(func.count())
            .select_from(StudentAnswer)
            .where(StudentAnswer.attempt_id == attempt_id)
        )
        or 0
    )


def student_exam_summary(
    database: Session,
    student_id: UUID,
    exam: Examination,
    assignment: ExaminationAssignment,
    now: datetime,
) -> dict[str, Any]:
    attempts = list(
        database.scalars(
            select(ExaminationAttempt)
            .where(
                ExaminationAttempt.examination_id == exam.id,
                ExaminationAttempt.student_id == student_id,
            )
            .order_by(ExaminationAttempt.attempt_number.desc())
        )
    )
    attempts_used = len(attempts)
    remaining = max(0, exam.max_attempts - attempts_used)
    status = str(exam.status)
    start = as_utc(exam.starts_at)
    end = as_utc(exam.ends_at)
    active_attempt = next(
        (row for row in attempts if row.status == AttemptStatus.IN_PROGRESS), None
    )
    latest_attempt = attempts[0] if attempts else None
    attempt_results = {}
    if attempts:
        result_rows = database.scalars(
            select(ExaminationResult).where(
                ExaminationResult.attempt_id.in_([row.id for row in attempts])
            )
        )
        attempt_results = {row.attempt_id: row for row in result_rows}
    reason = None
    can_start = False
    if assignment.status != AssignmentStatus.ASSIGNED:
        reason = "This assignment is no longer active."
    elif active_attempt:
        reason = "Resume your in-progress attempt."
        can_start = True
    elif status == ExamStatus.ARCHIVED:
        reason = "This examination is archived."
    elif status == ExamStatus.DRAFT:
        reason = "This examination has not been published."
    elif now < start:
        reason = "This examination is not open yet."
    elif now >= end or status == ExamStatus.COMPLETED:
        reason = "The examination window has closed."
    elif remaining <= 0:
        reason = "You have used all allowed attempts."
    else:
        can_start = True
    if status == ExamStatus.PUBLISHED and start <= now < end:
        status = ExamStatus.ACTIVE
    if now >= end and status in {ExamStatus.PUBLISHED, ExamStatus.ACTIVE}:
        status = ExamStatus.COMPLETED
    return {
        "id": exam.id,
        "title": exam.title,
        "subject": exam.subject,
        "description": exam.description,
        "duration_minutes": exam.duration_minutes,
        "total_marks": money(exam.total_marks),
        "passing_marks": money(exam.passing_marks),
        "starts_at": as_utc(exam.starts_at),
        "ends_at": as_utc(exam.ends_at),
        "status": status,
        "attempts_used": attempts_used,
        "attempts_remaining": remaining,
        "can_start": can_start,
        "availability_reason": reason,
        "latest_attempt_status": str(latest_attempt.status) if latest_attempt else None,
        "active_attempt_id": active_attempt.id if active_attempt else None,
        "require_proctoring": exam.require_proctoring,
        "require_microphone": exam.require_microphone,
        "require_fullscreen": exam.require_fullscreen,
        "instructions": exam.instructions,
        "attempt_history": [
            {
                "id": row.id,
                "attempt_number": row.attempt_number,
                "status": str(row.status),
                "started_at": as_utc(row.started_at),
                "submitted_at": as_utc(row.submitted_at),
                "result_publication_status": str(attempt_results[row.id].publication_status)
                if row.id in attempt_results
                else None,
                "result_id": attempt_results[row.id].id
                if row.id in attempt_results
                and attempt_results[row.id].publication_status == PublicationStatus.PUBLISHED
                else None,
            }
            for row in reversed(attempts)
        ],
    }


def list_student_exams(
    database: Session, student_id: UUID, *, category: str, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    now = utcnow()
    rows = database.execute(
        select(Examination, ExaminationAssignment)
        .join(ExaminationAssignment, ExaminationAssignment.examination_id == Examination.id)
        .where(
            ExaminationAssignment.student_id == student_id,
            ExaminationAssignment.status == AssignmentStatus.ASSIGNED,
        )
        .order_by(Examination.starts_at)
    ).all()
    summaries = [
        student_exam_summary(database, student_id, exam, assignment, now)
        for exam, assignment in rows
    ]
    if category != "all":

        def matches(item: dict[str, Any]) -> bool:
            if category == "upcoming":
                return item["status"] == ExamStatus.PUBLISHED and as_utc(item["starts_at"]) > now
            if category == "available":
                return item["can_start"] and not item["active_attempt_id"]
            if category == "in_progress":
                return bool(item["active_attempt_id"])
            if category == "completed":
                return item["latest_attempt_status"] in {
                    AttemptStatus.SUBMITTED,
                    AttemptStatus.EXPIRED,
                }
            if category == "missed":
                return as_utc(item["ends_at"]) <= now and item["latest_attempt_status"] not in {
                    AttemptStatus.SUBMITTED,
                    AttemptStatus.EXPIRED,
                }
            return False

        summaries = [item for item in summaries if matches(item)]
    total = len(summaries)
    return summaries[offset : offset + limit], total


def get_student_exam(database: Session, student_id: UUID, exam_id: UUID) -> dict[str, Any]:
    exam = database.get(Examination, exam_id)
    if exam is None or exam.status == ExamStatus.ARCHIVED:
        raise ExaminationError(404, "Examination not found.")
    assignment = _assignment_for(database, exam.id, student_id)
    summary = student_exam_summary(database, student_id, exam, assignment, utcnow())
    consent = None
    enrolled = False
    if exam.require_proctoring:
        from app.models.proctoring import BiometricConsent

        consent = database.scalar(
            select(BiometricConsent).where(BiometricConsent.user_id == student_id)
        )
        enrollment = database.scalar(
            select(FaceEnrollment).where(FaceEnrollment.user_id == student_id)
        )
        enrolled = bool(enrollment and enrollment.status == "active")
    summary.update(
        {
            "consent_granted": bool(
                consent
                and consent.is_granted
                and consent.withdrawn_at is None
                and consent.policy_version == get_proctoring_settings().consent_policy_version
            ),
            "enrollment_available": enrolled,
            "identity_verification_enabled": False,
            "identity_note": "Identity matching remains disabled pending real-data calibration.",
        }
    )
    return summary


def _validate_start_window(exam: Examination, now: datetime) -> None:
    if exam.status not in {ExamStatus.PUBLISHED, ExamStatus.ACTIVE}:
        raise ExaminationError(409, "This examination is not accepting attempts.")
    if now < as_utc(exam.starts_at):
        raise ExaminationError(409, "This examination is not open yet.")
    if now >= as_utc(exam.ends_at):
        raise ExaminationError(409, "The examination window has closed.")


def start_attempt(
    database: Session, student: User, exam_id: UUID, *, proctoring_ready: bool
) -> ExaminationAttempt:
    exam = database.scalar(select(Examination).where(Examination.id == exam_id).with_for_update())
    if exam is None or exam.status == ExamStatus.ARCHIVED:
        raise ExaminationError(404, "Examination not found.")
    assignment = database.scalar(
        select(ExaminationAssignment)
        .where(
            ExaminationAssignment.examination_id == exam.id,
            ExaminationAssignment.student_id == student.id,
            ExaminationAssignment.status == AssignmentStatus.ASSIGNED,
        )
        .with_for_update()
    )
    if assignment is None:
        raise ExaminationError(404, "Examination assignment not found.")
    in_progress = database.scalar(
        select(ExaminationAttempt)
        .where(
            ExaminationAttempt.examination_id == exam.id,
            ExaminationAttempt.student_id == student.id,
            ExaminationAttempt.status == AttemptStatus.IN_PROGRESS,
        )
        .with_for_update()
    )
    if in_progress:
        return in_progress
    now = utcnow()
    _validate_start_window(exam, now)
    attempts = list(
        database.scalars(
            select(ExaminationAttempt).where(
                ExaminationAttempt.examination_id == exam.id,
                ExaminationAttempt.student_id == student.id,
            )
        )
    )
    if len(attempts) >= exam.max_attempts:
        raise ExaminationError(409, "You have used all allowed attempts for this examination.")
    links = _exam_questions(database, exam.id)
    if not links or any(not link.question_snapshot for link in links):
        raise ExaminationError(409, "This examination is missing its published question snapshot.")
    proctoring_settings = get_proctoring_settings()
    if exam.require_proctoring:
        if not proctoring_ready:
            raise ExaminationError(
                422, "Complete the requested camera and consent checks before starting."
            )
        if not proctoring_settings.enabled:
            raise ExaminationError(503, "Required proctoring is unavailable on this server.")
        if not has_active_consent(database, student.id, proctoring_settings):
            raise ExaminationError(
                403, "Current biometric consent is required for this examination."
            )
        active_sessions = list(
            database.scalars(
                select(ProctoringSession)
                .where(
                    ProctoringSession.user_id == student.id,
                    ProctoringSession.status == SessionStatus.ACTIVE,
                )
                .with_for_update()
            )
        )
        if any(session.exam_attempt_id is not None for session in active_sessions):
            raise ExaminationError(
                409, "Finish the other examination attempt before starting this examination."
            )
        # A standalone proctoring window is already the student's active,
        # consented session. Reassociate it with the attempt so the database's
        # one-active-session invariant is preserved and its observations reach
        # the examination monitor instead of blocking exam start.
        active_session = active_sessions[0] if active_sessions else None
    if exam.require_microphone and not exam.require_proctoring:
        raise ExaminationError(
            409, "The examination microphone requirement is not configured correctly."
        )

    ordered_links = list(links)
    if exam.randomize_questions:
        random.SystemRandom().shuffle(ordered_links)
    question_order = [str(link.id) for link in ordered_links]
    option_order: dict[str, list[str]] = {}
    for link in links:
        options = [str(option["id"]) for option in link.question_snapshot.get("options", [])]
        if exam.randomize_options:
            random.SystemRandom().shuffle(options)
        option_order[str(link.id)] = options
    expires_at = min(now + timedelta(minutes=exam.duration_minutes), as_utc(exam.ends_at))
    if expires_at <= now:
        raise ExaminationError(409, "The examination window has closed.")
    attempt = ExaminationAttempt(
        assignment_id=assignment.id,
        examination_id=exam.id,
        student_id=student.id,
        attempt_number=len(attempts) + 1,
        status=AttemptStatus.IN_PROGRESS,
        started_at=now,
        expires_at=expires_at,
        question_order=question_order,
        option_order=option_order,
    )
    database.add(attempt)
    try:
        database.flush()
        if exam.require_proctoring:
            if active_session is not None:
                active_session.exam_attempt_id = attempt.id
                active_session.label = f"Exam: {exam.title[:95]}"
                active_session.last_activity_at = now
                active_session.details = {
                    **(active_session.details or {}),
                    "associated_with_examination": True,
                    "examination_attempt_id": str(attempt.id),
                    "standalone_session_reused": True,
                }
            else:
                enrollment = database.scalar(
                    select(FaceEnrollment).where(FaceEnrollment.user_id == student.id)
                )
                session = ProctoringSession(
                    user_id=student.id,
                    enrollment_id=enrollment.id
                    if enrollment and enrollment.status == "active"
                    else None,
                    exam_attempt_id=attempt.id,
                    status=SessionStatus.ACTIVE,
                    label=f"Exam: {exam.title[:95]}",
                    started_at=now,
                    last_activity_at=now,
                    details={
                        "raw_media_recorded": False,
                        "browser_monitoring": "best_effort",
                        "operational_verification": False,
                        "examination_attempt_id": str(attempt.id),
                    },
                )
                database.add(session)
        database.commit()
    except IntegrityError as error:
        database.rollback()
        existing = database.scalar(
            select(ExaminationAttempt).where(
                ExaminationAttempt.examination_id == exam_id,
                ExaminationAttempt.student_id == student.id,
                ExaminationAttempt.status == AttemptStatus.IN_PROGRESS,
            )
        )
        if existing:
            return existing
        raise ExaminationError(
            409, "Another request changed the attempt. Refresh and try again."
        ) from error
    database.refresh(attempt)
    return attempt


def get_attempt_proctoring_session(database: Session, attempt_id: UUID) -> ProctoringSession | None:
    return database.scalar(
        select(ProctoringSession).where(ProctoringSession.exam_attempt_id == attempt_id)
    )


def _validate_answer(snapshot: dict[str, Any], answer: Any) -> Any:
    kind = snapshot["question_type"]
    option_ids = {str(option["id"]) for option in snapshot.get("options", [])}
    if answer is None or answer == "" or answer == []:
        return None
    if kind in {QuestionType.SINGLE_CHOICE, QuestionType.TRUE_FALSE}:
        if not isinstance(answer, str) or answer not in option_ids:
            raise ExaminationError(422, "Select one of the available answer options.")
        return answer
    if kind == QuestionType.MULTIPLE_CHOICE:
        if not isinstance(answer, list) or not all(isinstance(item, str) for item in answer):
            raise ExaminationError(422, "Select one or more available answer options.")
        if (
            len(answer) > len(option_ids)
            or len(set(answer)) != len(answer)
            or not set(answer).issubset(option_ids)
        ):
            raise ExaminationError(422, "Selected answer options are invalid.")
        return answer
    if kind in {QuestionType.SHORT_ANSWER, QuestionType.LONG_ANSWER}:
        if not isinstance(answer, str) or len(answer) > 10000:
            raise ExaminationError(
                422, "Written answers must be text within the 10,000-character limit."
            )
        return answer.strip() or None
    raise ExaminationError(422, "This question type is not supported.")


def _answer_row(
    database: Session, attempt: ExaminationAttempt, link: ExaminationQuestion
) -> StudentAnswer | None:
    return database.scalar(
        select(StudentAnswer)
        .where(
            StudentAnswer.attempt_id == attempt.id,
            StudentAnswer.examination_question_id == link.id,
        )
        .with_for_update()
    )


def save_answer(
    database: Session,
    student_id: UUID,
    attempt_id: UUID,
    question_id: UUID,
    payload: AnswerSaveRequest,
) -> StudentAnswer:
    attempt = database.scalar(
        select(ExaminationAttempt)
        .where(
            ExaminationAttempt.id == attempt_id,
            ExaminationAttempt.student_id == student_id,
        )
        .with_for_update()
    )
    if attempt is None:
        raise ExaminationError(404, "Examination attempt not found.")
    if attempt.status != AttemptStatus.IN_PROGRESS:
        raise ExaminationError(409, "Submitted answers can no longer be changed.")
    if utcnow() >= as_utc(attempt.expires_at):
        _finalize_attempt(database, attempt, AttemptStatus.EXPIRED)
        database.commit()
        raise ExaminationError(
            409, "The examination time has expired; your answers were submitted."
        )
    if str(question_id) not in (attempt.question_order or []):
        raise ExaminationError(404, "Question not found in this attempt.")
    link = database.scalar(
        select(ExaminationQuestion).where(
            ExaminationQuestion.id == question_id,
            ExaminationQuestion.examination_id == attempt.examination_id,
        )
    )
    if link is None or not link.question_snapshot:
        raise ExaminationError(404, "Question not found in this attempt.")
    row = _answer_row(database, attempt, link)
    if row is not None and payload.client_revision < row.client_revision:
        return row
    answer_value = _validate_answer(link.question_snapshot, payload.answer)
    if row is None:
        row = StudentAnswer(
            attempt_id=attempt.id,
            examination_question_id=link.id,
            answer_json=answer_value,
            marked_for_review=payload.marked_for_review,
            client_revision=payload.client_revision,
            saved_at=utcnow(),
        )
        database.add(row)
    elif payload.client_revision > row.client_revision:
        row.answer_json = answer_value
        row.marked_for_review = payload.marked_for_review
        row.client_revision = payload.client_revision
        row.saved_at = utcnow()
    try:
        database.commit()
    except IntegrityError as error:
        database.rollback()
        current_attempt = _attempt_or_404(database, attempt_id, student_id)
        current_link = database.get(ExaminationQuestion, question_id)
        row = _answer_row(database, current_attempt, current_link)
        if row is None:
            raise ExaminationError(
                409, "The answer changed concurrently. Retry the save."
            ) from error
        if payload.client_revision > row.client_revision:
            row.answer_json = answer_value
            row.marked_for_review = payload.marked_for_review
            row.client_revision = payload.client_revision
            row.saved_at = utcnow()
            database.commit()
    database.refresh(row)
    return row


def _latest_grade(database: Session, answer_id: UUID) -> GradeRecord | None:
    return database.scalar(
        select(GradeRecord)
        .where(GradeRecord.answer_id == answer_id)
        .order_by(GradeRecord.revision.desc())
        .limit(1)
    )


def _new_grade(
    database: Session,
    answer: StudentAnswer,
    *,
    grader_id: UUID | None,
    kind: str,
    awarded: float,
    maximum: float,
    feedback: str = "",
) -> GradeRecord:
    revision = (
        int(
            database.scalar(
                select(func.max(GradeRecord.revision)).where(GradeRecord.answer_id == answer.id)
            )
            or 0
        )
        + 1
    )
    grade = GradeRecord(
        answer_id=answer.id,
        grader_id=grader_id,
        grade_type=kind,
        marks_awarded=round(awarded, 2),
        max_marks=round(maximum, 2),
        feedback=feedback[:4000],
        revision=revision,
        graded_at=utcnow(),
    )
    database.add(grade)
    return grade


def _automatic_score(snapshot: dict[str, Any], answer: Any) -> float:
    if answer is None or answer == "" or answer == []:
        return 0.0
    correct = {
        str(option["id"])
        for option in snapshot.get("options", [])
        if option.get("is_correct") is True
    }
    if snapshot["question_type"] == QuestionType.MULTIPLE_CHOICE:
        return money(snapshot["marks"]) if set(answer) == correct else 0.0
    return money(snapshot["marks"]) if answer in correct else 0.0


def _recalculate_result(database: Session, attempt: ExaminationAttempt) -> ExaminationResult:
    exam = database.get(Examination, attempt.examination_id)
    answers = list(
        database.scalars(select(StudentAnswer).where(StudentAnswer.attempt_id == attempt.id))
    )
    total = sum(
        money(database.get(ExaminationQuestion, row.examination_question_id).marks)
        for row in answers
    )
    awarded = 0.0
    pending = False
    for answer in answers:
        grade = _latest_grade(database, answer.id)
        if grade:
            awarded += money(grade.marks_awarded)
        else:
            pending = True
    result = database.scalar(
        select(ExaminationResult).where(ExaminationResult.attempt_id == attempt.id)
    )
    if result is None:
        result = ExaminationResult(
            attempt_id=attempt.id,
            examination_id=attempt.examination_id,
            student_id=attempt.student_id,
            total_marks=total,
            marks_obtained=0,
        )
        database.add(result)
        database.flush()
    result.total_marks = round(total, 2)
    result.marks_obtained = round(awarded, 2)
    result.grading_status = GradingStatus.PENDING_MANUAL if pending else GradingStatus.COMPLETE
    if pending or total <= 0:
        result.percentage = None
        result.passed = None
    else:
        result.percentage = round(awarded / total * 100, 3)
        result.passed = awarded >= money(exam.passing_marks)
        if result.publication_status == PublicationStatus.PUBLISHED:
            # A published result is immutable until an explicit admin grade revision
            # and republication; grading endpoints reset it to pending first.
            result.publication_status = PublicationStatus.PENDING
            result.published_at = None
            result.published_by = None
    return result


def _finalize_attempt(
    database: Session, attempt: ExaminationAttempt, status: AttemptStatus
) -> ExaminationAttempt:
    if attempt.status != AttemptStatus.IN_PROGRESS:
        return attempt
    links = _exam_questions(database, attempt.examination_id)
    answer_by_question = {
        row.examination_question_id: row
        for row in database.scalars(
            select(StudentAnswer).where(StudentAnswer.attempt_id == attempt.id)
        )
    }
    for link in links:
        answer = answer_by_question.get(link.id)
        if answer is None:
            answer = StudentAnswer(
                attempt_id=attempt.id,
                examination_question_id=link.id,
                answer_json=None,
                marked_for_review=False,
                client_revision=0,
                saved_at=utcnow(),
            )
            database.add(answer)
            database.flush()
        snapshot = link.question_snapshot or {}
        if (
            snapshot.get("question_type") in {QuestionType.SHORT_ANSWER, QuestionType.LONG_ANSWER}
            and str(answer.answer_json or "").strip()
        ):
            continue
        if not _latest_grade(database, answer.id):
            score = _automatic_score(snapshot, answer.answer_json)
            _new_grade(
                database,
                answer,
                grader_id=None,
                kind="automatic",
                awarded=score,
                maximum=money(link.marks),
                feedback=(
                    "Automatically graded by exact answer matching."
                    if snapshot.get("question_type")
                    not in {QuestionType.SHORT_ANSWER, QuestionType.LONG_ANSWER}
                    else "No written answer was submitted."
                ),
            )
    attempt.status = status
    attempt.submitted_at = utcnow()
    database.flush()
    _recalculate_result(database, attempt)
    database.flush()
    return attempt


def submit_attempt(
    database: Session, student_id: UUID, attempt_id: UUID, *, force_expired: bool = False
) -> ExaminationAttempt:
    attempt = database.scalar(
        select(ExaminationAttempt)
        .where(
            ExaminationAttempt.id == attempt_id,
            ExaminationAttempt.student_id == student_id,
        )
        .with_for_update()
    )
    if attempt is None:
        raise ExaminationError(404, "Examination attempt not found.")
    if attempt.status != AttemptStatus.IN_PROGRESS:
        return attempt
    status = (
        AttemptStatus.EXPIRED
        if force_expired or utcnow() >= as_utc(attempt.expires_at)
        else AttemptStatus.SUBMITTED
    )
    _finalize_attempt(database, attempt, status)
    proctoring_session = database.scalar(
        select(ProctoringSession).where(
            ProctoringSession.exam_attempt_id == attempt.id,
            ProctoringSession.status == SessionStatus.ACTIVE,
        )
    )
    if proctoring_session:
        proctoring_session.status = SessionStatus.COMPLETED
        proctoring_session.ended_at = utcnow()
        proctoring_session.termination_reason = "Examination attempt ended."
    database.commit()
    database.refresh(attempt)
    return attempt


def expire_due_attempts(database: Session, *, limit: int = 100) -> int:
    due = list(
        database.scalars(
            select(ExaminationAttempt)
            .where(
                ExaminationAttempt.status == AttemptStatus.IN_PROGRESS,
                ExaminationAttempt.expires_at <= utcnow(),
            )
            .order_by(ExaminationAttempt.expires_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    count = 0
    for attempt in due:
        _finalize_attempt(database, attempt, AttemptStatus.EXPIRED)
        session = database.scalar(
            select(ProctoringSession).where(
                ProctoringSession.exam_attempt_id == attempt.id,
                ProctoringSession.status == SessionStatus.ACTIVE,
            )
        )
        if session:
            session.status = SessionStatus.COMPLETED
            session.ended_at = utcnow()
            session.termination_reason = "Examination attempt expired."
        count += 1
    if count:
        database.commit()
    return count


def get_attempt_for_student(
    database: Session, student_id: UUID, attempt_id: UUID
) -> ExaminationAttempt:
    attempt = _attempt_or_404(database, attempt_id, student_id)
    if attempt.status == AttemptStatus.IN_PROGRESS and utcnow() >= as_utc(attempt.expires_at):
        submit_attempt(database, student_id, attempt.id, force_expired=True)
        attempt = _attempt_or_404(database, attempt_id, student_id)
    return attempt


def serialize_attempt(database: Session, attempt: ExaminationAttempt) -> dict[str, Any]:
    exam = database.get(Examination, attempt.examination_id)
    links_by_id = {str(link.id): link for link in _exam_questions(database, attempt.examination_id)}
    answers = {
        str(answer.examination_question_id): answer
        for answer in database.scalars(
            select(StudentAnswer).where(StudentAnswer.attempt_id == attempt.id)
        )
    }
    questions = []
    for link_id in attempt.question_order or []:
        link = links_by_id.get(str(link_id))
        if not link or not link.question_snapshot:
            continue
        snapshot = link.question_snapshot
        option_ids = (attempt.option_order or {}).get(str(link.id), [])
        options_by_id = {str(option["id"]): option for option in snapshot.get("options", [])}
        options = [
            {"id": option_id, "text": options_by_id[option_id]["text"]}
            for option_id in option_ids
            if option_id in options_by_id
        ]
        questions.append(
            {
                "examination_question_id": link.id,
                "question_type": snapshot["question_type"],
                "question_text": snapshot["question_text"],
                "subject": snapshot["subject"],
                "difficulty": snapshot["difficulty"],
                "marks": money(link.marks),
                "options": options,
            }
        )
    answer_rows = [
        {
            "examination_question_id": row.examination_question_id,
            "answer": row.answer_json,
            "marked_for_review": row.marked_for_review,
            "client_revision": row.client_revision,
            "saved_at": as_utc(row.saved_at),
        }
        for row in answers.values()
    ]
    session = get_attempt_proctoring_session(database, attempt.id)
    return {
        "id": attempt.id,
        "examination_id": exam.id,
        "examination_title": exam.title,
        "status": str(attempt.status),
        "attempt_number": attempt.attempt_number,
        "started_at": as_utc(attempt.started_at),
        "expires_at": as_utc(attempt.expires_at),
        "submitted_at": as_utc(attempt.submitted_at),
        "server_time": utcnow(),
        "total_marks": money(exam.total_marks),
        "passing_marks": money(exam.passing_marks),
        "require_proctoring": exam.require_proctoring,
        "require_microphone": exam.require_microphone,
        "require_fullscreen": exam.require_fullscreen,
        "proctoring_session_id": session.id if session else None,
        "questions": questions,
        "answers": answer_rows,
    }


def admin_attempt_detail(database: Session, attempt_id: UUID) -> dict[str, Any]:
    attempt = database.get(ExaminationAttempt, attempt_id)
    if attempt is None:
        raise ExaminationError(404, "Examination attempt not found.")
    student = database.get(User, attempt.student_id)
    answers = list(
        database.scalars(
            select(StudentAnswer)
            .where(StudentAnswer.attempt_id == attempt.id)
            .order_by(StudentAnswer.saved_at)
        )
    )
    details = []
    for answer in answers:
        link = database.get(ExaminationQuestion, answer.examination_question_id)
        snapshot = link.question_snapshot or {}
        grade = _latest_grade(database, answer.id)
        details.append(
            {
                "id": answer.id,
                "examination_question_id": link.id,
                "question_text": snapshot.get("question_text"),
                "question_type": snapshot.get("question_type"),
                "answer": answer.answer_json,
                "marks_available": money(link.marks),
                "marks_awarded": money(grade.marks_awarded) if grade else None,
                "feedback": grade.feedback if grade else "",
                "grade_type": grade.grade_type if grade else None,
                "revision": grade.revision if grade else 0,
                "pending_manual": bool(
                    snapshot.get("question_type")
                    in {QuestionType.SHORT_ANSWER, QuestionType.LONG_ANSWER}
                    and answer.answer_json
                    and not grade
                ),
                "marked_for_review": answer.marked_for_review,
            }
        )
    result = database.scalar(
        select(ExaminationResult).where(ExaminationResult.attempt_id == attempt.id)
    )
    return {
        "attempt": serialize_attempt(database, attempt),
        "student": {"id": str(student.id), "name": student.full_name, "email": student.email},
        "answers": details,
        "result": serialize_admin_result(result) if result else None,
    }


def grade_attempt(
    database: Session, admin: User, attempt_id: UUID, payload: ManualGradingRequest
) -> ExaminationResult:
    attempt = database.scalar(
        select(ExaminationAttempt).where(ExaminationAttempt.id == attempt_id).with_for_update()
    )
    if attempt is None:
        raise ExaminationError(404, "Examination attempt not found.")
    if attempt.status == AttemptStatus.IN_PROGRESS:
        raise ExaminationError(409, "An attempt must be submitted before grading.")
    ids = [item.answer_id for item in payload.grades]
    if len(set(ids)) != len(ids):
        raise ExaminationError(422, "An answer can appear only once in a grading request.")
    for item in payload.grades:
        answer = database.scalar(
            select(StudentAnswer).where(
                StudentAnswer.id == item.answer_id,
                StudentAnswer.attempt_id == attempt.id,
            )
        )
        if answer is None:
            raise ExaminationError(404, "One or more answers do not belong to this attempt.")
        link = database.get(ExaminationQuestion, answer.examination_question_id)
        snapshot = link.question_snapshot or {}
        if snapshot.get("question_type") not in {
            QuestionType.SHORT_ANSWER,
            QuestionType.LONG_ANSWER,
        }:
            raise ExaminationError(422, "Only written answers can be manually graded.")
        if not answer.answer_json:
            raise ExaminationError(
                422, "An unanswered written question does not need manual grading."
            )
        maximum = money(link.marks)
        if item.marks_awarded > maximum:
            raise ExaminationError(422, "Marks awarded cannot exceed the question maximum.")
        _new_grade(
            database,
            answer,
            grader_id=admin.id,
            kind="manual",
            awarded=item.marks_awarded,
            maximum=maximum,
            feedback=item.feedback.strip(),
        )
    result = database.scalar(
        select(ExaminationResult)
        .where(ExaminationResult.attempt_id == attempt.id)
        .with_for_update()
    )
    if result:
        result.publication_status = PublicationStatus.PENDING
        result.published_at = None
        result.published_by = None
    database.flush()
    result = _recalculate_result(database, attempt)
    database.commit()
    database.refresh(result)
    return result


def serialize_admin_result(result: ExaminationResult) -> dict[str, Any]:
    return {
        "id": str(result.id),
        "attempt_id": str(result.attempt_id),
        "examination_id": str(result.examination_id),
        "student_id": str(result.student_id),
        "total_marks": money(result.total_marks),
        "marks_obtained": money(result.marks_obtained),
        "percentage": float(result.percentage) if result.percentage is not None else None,
        "passed": result.passed,
        "grading_status": str(result.grading_status),
        "publication_status": str(result.publication_status),
        "feedback": result.feedback,
        "published_at": as_utc(result.published_at),
    }


def publish_result(
    database: Session, admin: User, attempt_id: UUID, feedback: str
) -> ExaminationResult:
    attempt = database.get(ExaminationAttempt, attempt_id)
    if attempt is None:
        raise ExaminationError(404, "Examination attempt not found.")
    result = database.scalar(
        select(ExaminationResult)
        .where(ExaminationResult.attempt_id == attempt.id)
        .with_for_update()
    )
    if result is None:
        raise ExaminationError(404, "Result not found.")
    if result.grading_status != GradingStatus.COMPLETE:
        raise ExaminationError(409, "Complete manual grading before publishing this result.")
    result.feedback = feedback.strip()
    result.publication_status = PublicationStatus.PUBLISHED
    result.published_by = admin.id
    result.published_at = utcnow()
    database.commit()
    database.refresh(result)
    return result


def student_result(database: Session, student_id: UUID, result_id: UUID) -> dict[str, Any]:
    result = database.scalar(
        select(ExaminationResult).where(
            ExaminationResult.id == result_id,
            ExaminationResult.student_id == student_id,
            ExaminationResult.publication_status == PublicationStatus.PUBLISHED,
        )
    )
    if result is None:
        raise ExaminationError(404, "Published result not found.")
    return _student_result_detail(database, result)


def _student_result_detail(database: Session, result: ExaminationResult) -> dict[str, Any]:
    exam = database.get(Examination, result.examination_id)
    attempt = database.get(ExaminationAttempt, result.attempt_id)
    answers = list(
        database.scalars(select(StudentAnswer).where(StudentAnswer.attempt_id == attempt.id))
    )
    release = exam.answer_release_at is not None and utcnow() >= as_utc(exam.answer_release_at)
    question_results = []
    for answer in answers:
        link = database.get(ExaminationQuestion, answer.examination_question_id)
        snapshot = link.question_snapshot or {}
        grade = _latest_grade(database, answer.id)
        item = {
            "question_text": snapshot.get("question_text"),
            "question_type": snapshot.get("question_type"),
            "answer": answer.answer_json,
            "marks_available": money(link.marks),
            "marks_awarded": money(grade.marks_awarded) if grade else None,
            "feedback": grade.feedback if grade else "",
        }
        if release:
            item["correct_answers"] = [
                option["text"] for option in snapshot.get("options", []) if option.get("is_correct")
            ]
            item["explanation"] = snapshot.get("explanation", "")
        question_results.append(item)
    return {
        **serialize_admin_result(result),
        "examination_title": exam.title,
        "attempt_number": attempt.attempt_number,
        "submitted_at": as_utc(attempt.submitted_at),
        "answers_released": release,
        "questions": question_results,
    }


def list_student_results(
    database: Session, student_id: UUID, *, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    base = select(ExaminationResult).where(
        ExaminationResult.student_id == student_id,
        ExaminationResult.publication_status == PublicationStatus.PUBLISHED,
    )
    count = (
        select(func.count())
        .select_from(ExaminationResult)
        .where(
            ExaminationResult.student_id == student_id,
            ExaminationResult.publication_status == PublicationStatus.PUBLISHED,
        )
    )
    rows = list(
        database.scalars(
            base.order_by(ExaminationResult.published_at.desc()).offset(offset).limit(limit)
        )
    )
    return [
        {
            **serialize_admin_result(row),
            "examination_title": database.get(Examination, row.examination_id).title,
            "attempt_number": database.get(ExaminationAttempt, row.attempt_id).attempt_number,
        }
        for row in rows
    ], int(database.scalar(count) or 0)


def list_admin_results(
    database: Session,
    *,
    exam_id: UUID | None,
    publication_status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[dict[str, Any]], int]:
    base = (
        select(ExaminationResult, User, Examination)
        .join(User, User.id == ExaminationResult.student_id)
        .join(Examination, Examination.id == ExaminationResult.examination_id)
    )
    count = select(func.count()).select_from(ExaminationResult)
    if exam_id:
        base = base.where(ExaminationResult.examination_id == exam_id)
        count = count.where(ExaminationResult.examination_id == exam_id)
    if publication_status:
        base = base.where(ExaminationResult.publication_status == publication_status)
        count = count.where(ExaminationResult.publication_status == publication_status)
    rows = database.execute(
        base.order_by(ExaminationResult.updated_at.desc()).offset(offset).limit(limit)
    ).all()
    return [
        {
            **serialize_admin_result(result),
            "student_name": student.full_name,
            "student_email": student.email,
            "examination_title": exam.title,
        }
        for result, student, exam in rows
    ], int(database.scalar(count) or 0)


def grading_queue(
    database: Session, *, exam_id: UUID | None, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    query = (
        select(ExaminationAttempt, User, Examination)
        .join(User, User.id == ExaminationAttempt.student_id)
        .join(Examination, Examination.id == ExaminationAttempt.examination_id)
        .join(ExaminationResult, ExaminationResult.attempt_id == ExaminationAttempt.id)
        .where(ExaminationResult.grading_status == GradingStatus.PENDING_MANUAL)
    )
    count_query = (
        select(func.count())
        .select_from(ExaminationResult)
        .where(ExaminationResult.grading_status == GradingStatus.PENDING_MANUAL)
    )
    if exam_id:
        query = query.where(ExaminationAttempt.examination_id == exam_id)
        count_query = count_query.where(ExaminationResult.examination_id == exam_id)
    total = int(database.scalar(count_query) or 0)
    attempts = database.execute(
        query.order_by(ExaminationAttempt.submitted_at).offset(offset).limit(limit)
    ).all()
    queue = []
    for attempt, student, exam in attempts:
        details = admin_attempt_detail(database, attempt.id)
        queue.append(
            {
                "attempt_id": str(attempt.id),
                "student_name": student.full_name,
                "student_email": student.email,
                "examination_title": exam.title,
                "submitted_at": as_utc(attempt.submitted_at),
                "written_answers": [
                    row
                    for row in details["answers"]
                    if row["pending_manual"] or row["grade_type"] == "manual"
                ],
                "result": details["result"],
            }
        )
    return queue, total


def admin_monitoring(
    database: Session, exam_id: UUID, connected_attempt_ids: set[str]
) -> dict[str, Any]:
    exam = database.get(Examination, exam_id)
    if exam is None:
        raise ExaminationError(404, "Examination not found.")
    assignments = list(
        database.execute(
            select(User, ExaminationAssignment)
            .join(ExaminationAssignment, ExaminationAssignment.student_id == User.id)
            .where(ExaminationAssignment.examination_id == exam.id)
            .order_by(User.full_name)
        ).all()
    )
    students = []
    for user, assignment in assignments:
        attempt = database.scalar(
            select(ExaminationAttempt)
            .where(
                ExaminationAttempt.examination_id == exam.id,
                ExaminationAttempt.student_id == user.id,
            )
            .order_by(ExaminationAttempt.attempt_number.desc())
            .limit(1)
        )
        if attempt is None and assignment.status == AssignmentStatus.REVOKED:
            continue
        students.append(
            {
                "student_id": str(user.id),
                "student_name": user.full_name,
                "student_email": user.email,
                "assignment_status": str(assignment.status),
                "attempt_id": str(attempt.id) if attempt else None,
                "attempt_number": attempt.attempt_number if attempt else None,
                "attempt_status": str(attempt.status) if attempt else None,
                "started_at": as_utc(attempt.started_at) if attempt else None,
                "expires_at": as_utc(attempt.expires_at) if attempt else None,
                "connection_status": (
                    "connected"
                    if attempt and str(attempt.id) in connected_attempt_ids
                    else "disconnected"
                ),
            }
        )
    active = sum(row["attempt_status"] == AttemptStatus.IN_PROGRESS for row in students)
    submitted = sum(
        row["attempt_status"] in {AttemptStatus.SUBMITTED, AttemptStatus.EXPIRED}
        for row in students
    )
    return {
        "examination": {
            "id": str(exam.id),
            "title": exam.title,
            "status": str(exam.status),
            "starts_at": as_utc(exam.starts_at),
            "ends_at": as_utc(exam.ends_at),
        },
        "assigned_count": len(
            [row for row in students if row["assignment_status"] == AssignmentStatus.ASSIGNED]
        ),
        "active_attempt_count": active,
        "submitted_attempt_count": submitted,
        "connection_scope": "This API process only.",
        "students": students,
    }


def examination_analytics(database: Session, exam_id: UUID | None = None) -> dict[str, Any]:
    exam_query = select(func.count()).select_from(Examination)
    attempt_query = select(func.count()).select_from(ExaminationAttempt)
    assignment_query = (
        select(func.count())
        .select_from(ExaminationAssignment)
        .where(ExaminationAssignment.status == AssignmentStatus.ASSIGNED)
    )
    result_query = select(ExaminationResult).where(
        ExaminationResult.publication_status == PublicationStatus.PUBLISHED,
        ExaminationResult.grading_status == GradingStatus.COMPLETE,
    )
    if exam_id:
        if database.get(Examination, exam_id) is None:
            raise ExaminationError(404, "Examination not found.")
        exam_query = exam_query.where(Examination.id == exam_id)
        attempt_query = attempt_query.where(ExaminationAttempt.examination_id == exam_id)
        assignment_query = assignment_query.where(ExaminationAssignment.examination_id == exam_id)
        result_query = result_query.where(ExaminationResult.examination_id == exam_id)
    exam_count = int(database.scalar(exam_query) or 0)
    attempt_count = int(database.scalar(attempt_query) or 0)
    assignment_count = int(database.scalar(assignment_query) or 0)
    final_attempts = (
        select(func.count(func.distinct(ExaminationAssignment.id)))
        .select_from(ExaminationAttempt)
        .join(
            ExaminationAssignment,
            ExaminationAssignment.examination_id == ExaminationAttempt.examination_id,
        )
        .where(
            ExaminationAssignment.student_id == ExaminationAttempt.student_id,
            ExaminationAssignment.status == AssignmentStatus.ASSIGNED,
            ExaminationAttempt.status.in_([AttemptStatus.SUBMITTED, AttemptStatus.EXPIRED]),
        )
    )
    if exam_id:
        final_attempts = final_attempts.where(ExaminationAttempt.examination_id == exam_id)
    final_count = int(database.scalar(final_attempts) or 0)
    results = list(database.scalars(result_query))
    percentages = [float(row.percentage) for row in results if row.percentage is not None]
    buckets = [0] * 10
    for percentage in percentages:
        buckets[min(9, max(0, int(percentage // 10)))] += 1
    pass_count = sum(row.passed is True for row in results)
    pending_manual_query = (
        select(func.count())
        .select_from(ExaminationResult)
        .where(ExaminationResult.grading_status == GradingStatus.PENDING_MANUAL)
    )
    if exam_id:
        pending_manual_query = pending_manual_query.where(
            ExaminationResult.examination_id == exam_id
        )
    pending_manual = int(database.scalar(pending_manual_query) or 0)
    question_performance: list[dict[str, Any]] = []
    if exam_id:
        links = _exam_questions(database, exam_id)
        latest_grade = aliased(GradeRecord)
        latest_grade_revision = (
            select(func.max(latest_grade.revision))
            .where(latest_grade.answer_id == StudentAnswer.id)
            .correlate(StudentAnswer)
            .scalar_subquery()
        )
        for link in links:
            answer_rows = database.execute(
                select(StudentAnswer, GradeRecord)
                .join(ExaminationAttempt, ExaminationAttempt.id == StudentAnswer.attempt_id)
                .join(ExaminationResult, ExaminationResult.attempt_id == ExaminationAttempt.id)
                .join(GradeRecord, GradeRecord.answer_id == StudentAnswer.id)
                .where(
                    StudentAnswer.examination_question_id == link.id,
                    ExaminationResult.grading_status == GradingStatus.COMPLETE,
                    ExaminationResult.publication_status == PublicationStatus.PUBLISHED,
                    GradeRecord.revision == latest_grade_revision,
                )
            ).all()
            scores = [money(grade.marks_awarded) for _, grade in answer_rows]
            question_performance.append(
                {
                    "examination_question_id": str(link.id),
                    "question_text": (link.question_snapshot or {}).get("question_text", ""),
                    "attempt_count": len(scores),
                    "average_marks": round(sum(scores) / len(scores), 2) if scores else None,
                    "average_percent": round(sum(scores) / len(scores) / money(link.marks) * 100, 2)
                    if scores
                    else None,
                }
            )
    from app.models.proctoring import ProctoringEvent, ProctoringSession

    event_query = (
        select(
            ProctoringEvent.event_type,
            ProctoringEvent.review_status,
            func.count(ProctoringEvent.id),
        )
        .join(ProctoringSession, ProctoringSession.id == ProctoringEvent.session_id)
        .where(ProctoringSession.exam_attempt_id.is_not(None))
    )
    if exam_id:
        event_query = event_query.where(
            ProctoringSession.exam_attempt_id.in_(
                select(ExaminationAttempt.id).where(ExaminationAttempt.examination_id == exam_id)
            )
        )
    event_rows = [
        {"event_type": event_type, "review_status": review_status, "count": int(count)}
        for event_type, review_status, count in database.execute(
            event_query.group_by(ProctoringEvent.event_type, ProctoringEvent.review_status)
        ).all()
    ]
    return {
        "total_examinations": exam_count,
        "total_attempts": attempt_count,
        "assigned_students": assignment_count,
        "completion_rate": round(final_count / assignment_count * 100, 2)
        if assignment_count
        else None,
        "average_score_percent": round(sum(percentages) / len(percentages), 2)
        if percentages
        else None,
        "highest_score_percent": max(percentages) if percentages else None,
        "lowest_score_percent": min(percentages) if percentages else None,
        "pass_rate": round(pass_count / len(results) * 100, 2) if results else None,
        "published_result_count": len(results),
        "score_distribution": [
            {"range": f"{index * 10}–{index * 10 + 9}", "count": count}
            for index, count in enumerate(buckets)
        ],
        "pending_manual_grading": pending_manual,
        "question_performance": question_performance,
        "proctoring_observations": event_rows,
    }

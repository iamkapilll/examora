"""REST APIs for examination authoring, delivery, grading, results, and analytics."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.dependencies.auth import Database, require_csrf
from app.dependencies.roles import AdminUser, StudentUser
from app.exams import attempts as attempt_service
from app.exams import catalog as catalog_service
from app.exams.errors import ExaminationError
from app.exams.realtime import connections, publish_attempt_update
from app.models.examination import (
    Examination,
    ExaminationAssignment,
    ExaminationAttempt,
    ExaminationQuestion,
    ExaminationResult,
    ExamStatus,
    Question,
    QuestionOption,
)
from app.models.proctoring import ProctoringEvent, ProctoringSession
from app.models.user import User
from app.proctoring.events import serialize_event
from app.schemas.examination import (
    AnswerSaveRequest,
    AttemptStartRequest,
    BulkAssignmentRequest,
    ExaminationCreate,
    ExaminationUpdate,
    ManualGradingRequest,
    QuestionBankCreate,
    QuestionCreate,
    QuestionPatch,
    ReplaceExamQuestions,
    ResultPublishRequest,
)

admin_router = APIRouter(prefix="/admin", tags=["examinations administration"])
student_router = APIRouter(tags=["student examinations"])


def _raise_domain_error(error: ExaminationError) -> None:
    raise HTTPException(status_code=error.status_code, detail=error.detail) from error


def _question_admin_view(database: Database, question: Question) -> dict:
    options = list(
        database.scalars(
            select(QuestionOption)
            .where(QuestionOption.question_id == question.id)
            .order_by(QuestionOption.position)
        )
    )
    return {
        "id": str(question.id),
        "bank_id": str(question.bank_id),
        "question_type": str(question.question_type),
        "question_text": question.question_text,
        "subject": question.subject,
        "difficulty": str(question.difficulty),
        "marks": catalog_service.money(question.marks),
        "explanation": question.explanation,
        "is_active": question.is_active,
        "options": [
            {
                "id": str(option.id),
                "text": option.option_text,
                "position": option.position,
                "is_correct": option.is_correct,
            }
            for option in options
        ],
    }


def _admin_exam_view(database: Database, exam: Examination) -> dict:
    links = list(
        database.scalars(
            select(ExaminationQuestion)
            .where(ExaminationQuestion.examination_id == exam.id)
            .order_by(ExaminationQuestion.position)
        )
    )
    assignments = int(
        database.scalar(
            select(func.count())
            .select_from(ExaminationAssignment)
            .where(
                ExaminationAssignment.examination_id == exam.id,
                ExaminationAssignment.status == "assigned",
            )
        )
        or 0
    )
    attempts = int(
        database.scalar(
            select(func.count())
            .select_from(ExaminationAttempt)
            .where(ExaminationAttempt.examination_id == exam.id)
        )
        or 0
    )
    return {
        "id": str(exam.id),
        "title": exam.title,
        "description": exam.description,
        "subject": exam.subject,
        "instructions": exam.instructions,
        "duration_minutes": exam.duration_minutes,
        "total_marks": catalog_service.money(exam.total_marks),
        "passing_marks": catalog_service.money(exam.passing_marks),
        "starts_at": catalog_service.as_utc(exam.starts_at),
        "ends_at": catalog_service.as_utc(exam.ends_at),
        "status": catalog_service.effective_status(exam),
        "stored_status": str(exam.status),
        "max_attempts": exam.max_attempts,
        "randomize_questions": exam.randomize_questions,
        "randomize_options": exam.randomize_options,
        "require_proctoring": exam.require_proctoring,
        "require_microphone": exam.require_microphone,
        "require_fullscreen": exam.require_fullscreen,
        "answer_release_at": catalog_service.as_utc(exam.answer_release_at),
        "question_count": len(links),
        "question_marks_total": round(sum(catalog_service.money(link.marks) for link in links), 2),
        "assignment_count": assignments,
        "attempt_count": attempts,
        "questions": [
            {
                "examination_question_id": str(link.id),
                "question_id": str(link.question_id),
                "position": link.position,
                "marks": catalog_service.money(link.marks),
                "snapshot": link.question_snapshot,
                "question": _question_admin_view(
                    database, database.get(Question, link.question_id)
                ),
            }
            for link in links
        ],
        "created_at": catalog_service.as_utc(exam.created_at),
        "updated_at": catalog_service.as_utc(exam.updated_at),
    }


def _queue_attempt_update(
    background: BackgroundTasks, database: Database, attempt: ExaminationAttempt
) -> None:
    background.add_task(
        publish_attempt_update,
        attempt.examination_id,
        attempt.id,
        str(attempt.status),
        catalog_service.as_utc(attempt.expires_at).isoformat(),
        catalog_service.as_utc(attempt.submitted_at).isoformat() if attempt.submitted_at else None,
    )


@admin_router.get("/exams")
def admin_list_exams(
    _admin: AdminUser,
    database: Database,
    exam_status: Annotated[str | None, Query(alias="status", max_length=16)] = None,
    subject: str | None = Query(default=None, max_length=120),
    q: str | None = Query(default=None, max_length=180),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    catalog_service.update_exam_lifecycle(database)
    rows, total = catalog_service.list_examinations(
        database, status=exam_status, subject=subject, query=q, limit=limit, offset=offset
    )
    return {"examinations": [_admin_exam_view(database, row) for row in rows], "total": total}


@admin_router.post(
    "/exams", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_csrf)]
)
def admin_create_exam(payload: ExaminationCreate, admin: AdminUser, database: Database) -> dict:
    try:
        exam = catalog_service.create_examination(database, admin, payload)
        return _admin_exam_view(database, exam)
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.get("/exams/{exam_id}")
def admin_get_exam(exam_id: UUID, _admin: AdminUser, database: Database) -> dict:
    try:
        return _admin_exam_view(database, catalog_service.get_examination(database, exam_id))
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.patch("/exams/{exam_id}", dependencies=[Depends(require_csrf)])
def admin_update_exam(
    exam_id: UUID, payload: ExaminationUpdate, _admin: AdminUser, database: Database
) -> dict:
    try:
        exam = catalog_service.update_examination(database, exam_id, payload)
        return _admin_exam_view(database, exam)
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.delete("/exams/{exam_id}", dependencies=[Depends(require_csrf)])
def admin_delete_exam(exam_id: UUID, _admin: AdminUser, database: Database) -> dict:
    try:
        result, exam = catalog_service.delete_or_archive_examination(database, exam_id)
        return {"result": result, "examination": _admin_exam_view(database, exam) if exam else None}
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.post("/exams/{exam_id}/publish", dependencies=[Depends(require_csrf)])
def admin_publish_exam(exam_id: UUID, _admin: AdminUser, database: Database) -> dict:
    try:
        return _admin_exam_view(
            database,
            catalog_service.transition_examination(database, exam_id, ExamStatus.PUBLISHED),
        )
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.post("/exams/{exam_id}/complete", dependencies=[Depends(require_csrf)])
def admin_complete_exam(exam_id: UUID, _admin: AdminUser, database: Database) -> dict:
    try:
        return _admin_exam_view(
            database,
            catalog_service.transition_examination(database, exam_id, ExamStatus.COMPLETED),
        )
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.post("/exams/{exam_id}/archive", dependencies=[Depends(require_csrf)])
def admin_archive_exam(exam_id: UUID, _admin: AdminUser, database: Database) -> dict:
    try:
        return _admin_exam_view(
            database,
            catalog_service.transition_examination(database, exam_id, ExamStatus.ARCHIVED),
        )
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.put("/exams/{exam_id}/questions", dependencies=[Depends(require_csrf)])
def admin_replace_exam_questions(
    exam_id: UUID, payload: ReplaceExamQuestions, admin: AdminUser, database: Database
) -> dict:
    try:
        catalog_service.replace_exam_questions(database, admin.id, exam_id, payload)
        return _admin_exam_view(database, catalog_service.get_examination(database, exam_id))
    except ExaminationError as error:
        _raise_domain_error(error)
    except IntegrityError as error:
        database.rollback()
        raise HTTPException(
            status_code=409, detail="Question selection changed concurrently."
        ) from error


@admin_router.get("/exams/{exam_id}/assignments")
def admin_list_assignments(
    exam_id: UUID,
    _admin: AdminUser,
    database: Database,
    q: str | None = Query(default=None, max_length=200),
    assignment_status: Annotated[str | None, Query(alias="status", max_length=16)] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    try:
        rows, total = catalog_service.list_assignments(
            database, exam_id, query=q, status=assignment_status, limit=limit, offset=offset
        )
        return {
            "students": [
                {
                    "id": str(student.id),
                    "full_name": student.full_name,
                    "email": student.email,
                    "is_active": student.is_active,
                    "assigned": assignment.status == "assigned",
                    "assignment_status": str(assignment.status),
                    "assigned_at": catalog_service.as_utc(assignment.assigned_at),
                    "latest_attempt_status": latest,
                }
                for student, assignment, latest in rows
            ],
            "total": total,
        }
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.post("/exams/{exam_id}/assignments", dependencies=[Depends(require_csrf)])
def admin_assign_students(
    exam_id: UUID, payload: BulkAssignmentRequest, admin: AdminUser, database: Database
) -> dict:
    try:
        return catalog_service.assign_students(database, admin, exam_id, payload)
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.delete(
    "/exams/{exam_id}/assignments/{student_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(require_csrf)],
)
def admin_revoke_assignment(
    exam_id: UUID, student_id: UUID, _admin: AdminUser, database: Database
) -> Response:
    try:
        catalog_service.revoke_assignment(database, exam_id, student_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.get("/question-banks")
def admin_list_banks(
    admin: AdminUser,
    database: Database,
    q: str | None = Query(default=None, max_length=120),
    subject: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    rows, total = catalog_service.list_question_banks(
        database, admin_id=admin.id, query=q, subject=subject, limit=limit, offset=offset
    )
    return {
        "question_banks": [
            {
                "id": str(row.id),
                "name": row.name,
                "subject": row.subject,
                "description": row.description,
                "question_count": int(
                    database.scalar(
                        select(func.count()).select_from(Question).where(Question.bank_id == row.id)
                    )
                    or 0
                ),
            }
            for row in rows
        ],
        "total": total,
    }


@admin_router.post("/question-banks", status_code=201, dependencies=[Depends(require_csrf)])
def admin_create_bank(payload: QuestionBankCreate, admin: AdminUser, database: Database) -> dict:
    try:
        bank = catalog_service.create_question_bank(database, admin, payload)
        return {
            "id": str(bank.id),
            "name": bank.name,
            "subject": bank.subject,
            "description": bank.description,
        }
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.get("/question-banks/{bank_id}/questions")
def admin_list_questions(
    bank_id: UUID,
    admin: AdminUser,
    database: Database,
    q: str | None = Query(default=None, max_length=500),
    subject: str | None = Query(default=None, max_length=120),
    question_type: str | None = Query(default=None, max_length=32),
    difficulty: str | None = Query(default=None, max_length=16),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    try:
        rows, total = catalog_service.list_questions(
            database,
            admin_id=admin.id,
            bank_id=bank_id,
            query=q,
            subject=subject,
            question_type=question_type,
            difficulty=difficulty,
            limit=limit,
            offset=offset,
        )
        return {"questions": [_question_admin_view(database, row) for row in rows], "total": total}
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.post(
    "/question-banks/{bank_id}/questions", status_code=201, dependencies=[Depends(require_csrf)]
)
def admin_create_question(
    bank_id: UUID, payload: QuestionCreate, admin: AdminUser, database: Database
) -> dict:
    try:
        question = catalog_service.create_question(database, admin, bank_id, payload)
        return _question_admin_view(database, question)
    except ExaminationError as error:
        _raise_domain_error(error)
    except IntegrityError as error:
        database.rollback()
        raise HTTPException(
            status_code=409, detail="Question option positions must be unique."
        ) from error


@admin_router.patch("/questions/{question_id}", dependencies=[Depends(require_csrf)])
def admin_update_question(
    question_id: UUID, payload: QuestionPatch, admin: AdminUser, database: Database
) -> dict:
    try:
        question = catalog_service.update_question(database, admin.id, question_id, payload)
        return _question_admin_view(database, question)
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.delete(
    "/questions/{question_id}",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(require_csrf)],
)
def admin_delete_question(question_id: UUID, admin: AdminUser, database: Database) -> Response:
    try:
        catalog_service.delete_question(database, admin.id, question_id)
        return Response(status_code=204)
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.get("/students")
def admin_students(
    _admin: AdminUser,
    database: Database,
    exam_id: UUID | None = None,
    q: str | None = Query(default=None, max_length=200),
    active: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    if exam_id and database.get(Examination, exam_id) is None:
        raise HTTPException(status_code=404, detail="Examination not found.")
    rows, total = catalog_service.search_students(
        database, exam_id=exam_id, query=q, active=active, limit=limit, offset=offset
    )
    return {
        "students": [
            {
                "id": str(user.id),
                "full_name": user.full_name,
                "email": user.email,
                "is_active": user.is_active,
                "assigned": assigned,
                "assignment_status": assignment_status,
                "latest_attempt_status": latest,
            }
            for user, assigned, assignment_status, latest in rows
        ],
        "total": total,
    }


@admin_router.get("/exams/{exam_id}/monitoring")
def admin_monitoring(exam_id: UUID, _admin: AdminUser, database: Database) -> dict:
    attempt_service.expire_due_attempts(database)
    try:
        return attempt_service.admin_monitoring(
            database, exam_id, connections.connected_attempt_ids()
        )
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.get("/exams/{exam_id}/attempts")
def admin_exam_attempts(
    exam_id: UUID,
    _admin: AdminUser,
    database: Database,
    attempt_status: Annotated[str | None, Query(alias="status", max_length=16)] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    if database.get(Examination, exam_id) is None:
        raise HTTPException(status_code=404, detail="Examination not found.")
    attempt_service.expire_due_attempts(database)
    base = (
        select(ExaminationAttempt, User)
        .join(User, User.id == ExaminationAttempt.student_id)
        .where(ExaminationAttempt.examination_id == exam_id)
    )
    count = (
        select(func.count())
        .select_from(ExaminationAttempt)
        .where(ExaminationAttempt.examination_id == exam_id)
    )
    if attempt_status:
        base = base.where(ExaminationAttempt.status == attempt_status)
        count = count.where(ExaminationAttempt.status == attempt_status)
    total = int(database.scalar(count) or 0)
    rows = database.execute(
        base.order_by(ExaminationAttempt.started_at.desc()).offset(offset).limit(limit)
    ).all()
    return {
        "attempts": [
            {
                "id": str(attempt.id),
                "student_id": str(student.id),
                "student_name": student.full_name,
                "student_email": student.email,
                "attempt_number": attempt.attempt_number,
                "status": str(attempt.status),
                "started_at": catalog_service.as_utc(attempt.started_at),
                "expires_at": catalog_service.as_utc(attempt.expires_at),
                "submitted_at": catalog_service.as_utc(attempt.submitted_at),
                "connection_status": "connected"
                if str(attempt.id) in connections.connected_attempt_ids()
                else "disconnected",
            }
            for attempt, student in rows
        ],
        "total": total,
    }


@admin_router.get("/attempts/{attempt_id}")
def admin_attempt_detail(attempt_id: UUID, _admin: AdminUser, database: Database) -> dict:
    try:
        details = attempt_service.admin_attempt_detail(database, attempt_id)
    except ExaminationError as error:
        _raise_domain_error(error)
    session = database.scalar(
        select(ProctoringSession).where(ProctoringSession.exam_attempt_id == attempt_id)
    )
    events = []
    if session:
        events = [
            serialize_event(event)
            for event in database.scalars(
                select(ProctoringEvent)
                .where(ProctoringEvent.session_id == session.id)
                .order_by(ProctoringEvent.occurred_at.desc())
                .limit(200)
            )
        ]
    return {
        **details,
        "proctoring_session_id": str(session.id) if session else None,
        "proctoring_events": events,
    }


@admin_router.get("/grading/queue")
def admin_grading_queue(
    _admin: AdminUser,
    database: Database,
    exam_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    rows, total = attempt_service.grading_queue(
        database, exam_id=exam_id, limit=limit, offset=offset
    )
    return {"attempts": rows, "total": total}


@admin_router.post("/attempts/{attempt_id}/grade", dependencies=[Depends(require_csrf)])
def admin_grade_attempt(
    attempt_id: UUID,
    payload: ManualGradingRequest,
    admin: AdminUser,
    database: Database,
    background: BackgroundTasks,
) -> dict:
    try:
        result = attempt_service.grade_attempt(database, admin, attempt_id, payload)
        attempt = database.get(ExaminationAttempt, attempt_id)
        if attempt:
            _queue_attempt_update(background, database, attempt)
        return attempt_service.serialize_admin_result(result)
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.get("/results")
def admin_results(
    _admin: AdminUser,
    database: Database,
    exam_id: UUID | None = None,
    publication_status: str | None = Query(default=None, max_length=24),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    rows, total = attempt_service.list_admin_results(
        database,
        exam_id=exam_id,
        publication_status=publication_status,
        limit=limit,
        offset=offset,
    )
    return {"results": rows, "total": total}


@admin_router.post("/attempts/{attempt_id}/publish-result", dependencies=[Depends(require_csrf)])
def admin_publish_result(
    attempt_id: UUID,
    payload: ResultPublishRequest,
    admin: AdminUser,
    database: Database,
    background: BackgroundTasks,
) -> dict:
    try:
        result = attempt_service.publish_result(database, admin, attempt_id, payload.feedback)
        attempt = database.get(ExaminationAttempt, attempt_id)
        if attempt:
            _queue_attempt_update(background, database, attempt)
        return attempt_service.serialize_admin_result(result)
    except ExaminationError as error:
        _raise_domain_error(error)


@admin_router.get("/analytics")
def admin_analytics(_admin: AdminUser, database: Database, exam_id: UUID | None = None) -> dict:
    try:
        return attempt_service.examination_analytics(database, exam_id)
    except ExaminationError as error:
        _raise_domain_error(error)


@student_router.get("/exams")
def student_exams(
    student: StudentUser,
    database: Database,
    category: str = Query(
        default="all", pattern="^(all|upcoming|available|in_progress|completed|missed)$"
    ),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    rows, total = attempt_service.list_student_exams(
        database, student.id, category=category, limit=limit, offset=offset
    )
    return {"examinations": rows, "total": total}


@student_router.get("/exams/{exam_id}")
def student_exam_detail(exam_id: UUID, student: StudentUser, database: Database) -> dict:
    try:
        return attempt_service.get_student_exam(database, student.id, exam_id)
    except ExaminationError as error:
        _raise_domain_error(error)


@student_router.post(
    "/exams/{exam_id}/attempts", status_code=201, dependencies=[Depends(require_csrf)]
)
def student_start_attempt(
    exam_id: UUID,
    payload: AttemptStartRequest,
    student: StudentUser,
    database: Database,
    background: BackgroundTasks,
) -> dict:
    try:
        attempt = attempt_service.start_attempt(
            database, student, exam_id, proctoring_ready=payload.proctoring_ready
        )
        _queue_attempt_update(background, database, attempt)
        return attempt_service.serialize_attempt(database, attempt)
    except ExaminationError as error:
        _raise_domain_error(error)


@student_router.get("/attempts/{attempt_id}")
def student_get_attempt(attempt_id: UUID, student: StudentUser, database: Database) -> dict:
    try:
        attempt = attempt_service.get_attempt_for_student(database, student.id, attempt_id)
        return attempt_service.serialize_attempt(database, attempt)
    except ExaminationError as error:
        _raise_domain_error(error)


@student_router.put(
    "/attempts/{attempt_id}/answers/{question_id}", dependencies=[Depends(require_csrf)]
)
def student_save_answer(
    attempt_id: UUID,
    question_id: UUID,
    payload: AnswerSaveRequest,
    student: StudentUser,
    database: Database,
    background: BackgroundTasks,
) -> dict:
    try:
        answer = attempt_service.save_answer(database, student.id, attempt_id, question_id, payload)
        attempt = database.get(ExaminationAttempt, attempt_id)
        if attempt:
            background.add_task(
                connections.broadcast,
                {
                    "type": "answer_saved",
                    "attempt_id": str(attempt.id),
                    "question_id": str(question_id),
                    "client_revision": answer.client_revision,
                    "saved_at": catalog_service.as_utc(answer.saved_at).isoformat(),
                },
                attempt_id=attempt.id,
                exam_id=attempt.examination_id,
            )
        return {
            "saved": True,
            "examination_question_id": str(answer.examination_question_id),
            "marked_for_review": answer.marked_for_review,
            "client_revision": answer.client_revision,
            "saved_at": catalog_service.as_utc(answer.saved_at),
        }
    except ExaminationError as error:
        _raise_domain_error(error)
    except IntegrityError as error:
        database.rollback()
        raise HTTPException(
            status_code=409, detail="Answer changed concurrently. Retry the save."
        ) from error


@student_router.post("/attempts/{attempt_id}/submit", dependencies=[Depends(require_csrf)])
def student_submit_attempt(
    attempt_id: UUID,
    student: StudentUser,
    database: Database,
    background: BackgroundTasks,
) -> dict:
    try:
        attempt = attempt_service.submit_attempt(database, student.id, attempt_id)
        _queue_attempt_update(background, database, attempt)
        result = database.scalar(
            select(ExaminationResult).where(ExaminationResult.attempt_id == attempt.id)
        )
        return {
            "attempt": attempt_service.serialize_attempt(database, attempt),
            "result_status": result.grading_status if result else "pending_manual",
            "publication_status": result.publication_status if result else "pending_publication",
        }
    except ExaminationError as error:
        _raise_domain_error(error)


@student_router.get("/results")
def student_results(
    student: StudentUser,
    database: Database,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    rows, total = attempt_service.list_student_results(
        database, student.id, limit=limit, offset=offset
    )
    return {"results": rows, "total": total}


@student_router.get("/results/{result_id}")
def student_result_detail(result_id: UUID, student: StudentUser, database: Database) -> dict:
    try:
        return attempt_service.student_result(database, student.id, result_id)
    except ExaminationError as error:
        _raise_domain_error(error)


@student_router.get("/attempts/{attempt_id}/result")
def student_attempt_result(attempt_id: UUID, student: StudentUser, database: Database) -> dict:
    try:
        attempt = attempt_service.get_attempt_for_student(database, student.id, attempt_id)
    except ExaminationError as error:
        _raise_domain_error(error)
    result = database.scalar(
        select(ExaminationResult).where(
            ExaminationResult.attempt_id == attempt.id,
            ExaminationResult.student_id == student.id,
        )
    )
    if result is None or result.publication_status != "published":
        raise HTTPException(status_code=404, detail="A published result is not available yet.")
    return attempt_service.student_result(database, student.id, result.id)

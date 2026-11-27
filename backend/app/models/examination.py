"""Normalized examination, assignment, attempt, answer, and grading records."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ExamStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ACTIVE = "active"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class QuestionType(StrEnum):
    SINGLE_CHOICE = "single_choice"
    MULTIPLE_CHOICE = "multiple_choice"
    TRUE_FALSE = "true_false"
    SHORT_ANSWER = "short_answer"
    LONG_ANSWER = "long_answer"


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class AssignmentStatus(StrEnum):
    ASSIGNED = "assigned"
    REVOKED = "revoked"


class AttemptStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    EXPIRED = "expired"


class GradingStatus(StrEnum):
    PENDING_MANUAL = "pending_manual"
    COMPLETE = "complete"


class PublicationStatus(StrEnum):
    PENDING = "pending_publication"
    PUBLISHED = "published"


class QuestionBank(Base):
    __tablename__ = "question_banks"
    __table_args__ = (
        UniqueConstraint("created_by", "name", name="uq_question_banks_owner_name"),
        CheckConstraint("length(trim(name)) > 0", name="ck_question_banks_name_nonempty"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    subject: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        CheckConstraint(
            "question_type IN ("
            "'single_choice','multiple_choice','true_false','short_answer','long_answer')",
            name="ck_questions_type",
        ),
        CheckConstraint("difficulty IN ('easy','medium','hard')", name="ck_questions_difficulty"),
        CheckConstraint("marks > 0", name="ck_questions_marks_positive"),
        CheckConstraint("length(trim(question_text)) > 0", name="ck_questions_text_nonempty"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    bank_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("question_banks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    difficulty: Mapped[str] = mapped_column(
        String(16), nullable=False, default="medium", index=True
    )
    marks: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class QuestionOption(Base):
    __tablename__ = "question_options"
    __table_args__ = (
        UniqueConstraint("question_id", "position", name="uq_question_options_position"),
        CheckConstraint("position >= 0", name="ck_question_options_position_nonnegative"),
        CheckConstraint("length(trim(option_text)) > 0", name="ck_question_options_text_nonempty"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    question_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("questions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    option_text: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    is_correct: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Examination(Base):
    __tablename__ = "examinations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','published','active','completed','archived')",
            name="ck_examinations_status",
        ),
        CheckConstraint("duration_minutes BETWEEN 1 AND 240", name="ck_examinations_duration"),
        CheckConstraint("total_marks > 0", name="ck_examinations_total_marks_positive"),
        CheckConstraint(
            "passing_marks >= 0 AND passing_marks <= total_marks",
            name="ck_examinations_passing_marks",
        ),
        CheckConstraint("max_attempts BETWEEN 1 AND 10", name="ck_examinations_attempt_limit"),
        CheckConstraint("ends_at > starts_at", name="ck_examinations_schedule"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    subject: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    instructions: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    total_marks: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    passing_marks: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", index=True)
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    randomize_questions: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    randomize_options: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    require_proctoring: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    require_microphone: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    require_fullscreen: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    answer_release_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ExaminationQuestion(Base):
    __tablename__ = "examination_questions"
    __table_args__ = (
        UniqueConstraint("examination_id", "question_id", name="uq_exam_questions_question"),
        UniqueConstraint("examination_id", "position", name="uq_exam_questions_position"),
        CheckConstraint("position >= 0", name="ck_exam_questions_position_nonnegative"),
        CheckConstraint("marks > 0", name="ck_exam_questions_marks_positive"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    examination_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("examinations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("questions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    marks: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    question_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExaminationAssignment(Base):
    __tablename__ = "examination_assignments"
    __table_args__ = (
        UniqueConstraint("examination_id", "student_id", name="uq_exam_assignments_student"),
        CheckConstraint("status IN ('assigned','revoked')", name="ck_exam_assignments_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    examination_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("examinations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    student_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="assigned", index=True)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExaminationAttempt(Base):
    __tablename__ = "examination_attempts"
    __table_args__ = (
        UniqueConstraint(
            "examination_id", "student_id", "attempt_number", name="uq_exam_attempt_number"
        ),
        CheckConstraint("attempt_number > 0", name="ck_exam_attempt_number_positive"),
        CheckConstraint(
            "status IN ('in_progress','submitted','expired')", name="ck_exam_attempt_status"
        ),
        CheckConstraint("expires_at > started_at", name="ck_exam_attempt_deadline"),
        Index(
            "uq_exam_attempt_active_student",
            "examination_id",
            "student_id",
            unique=True,
            postgresql_where=text("status = 'in_progress'"),
            sqlite_where=text("status = 'in_progress'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    assignment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("examination_assignments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    examination_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("examinations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    student_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="in_progress", index=True
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    question_order: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    option_order: Mapped[dict[str, list[str]]] = mapped_column(
        JSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class StudentAnswer(Base):
    __tablename__ = "student_answers"
    __table_args__ = (
        UniqueConstraint(
            "attempt_id", "examination_question_id", name="uq_answers_attempt_question"
        ),
        CheckConstraint("client_revision >= 0", name="ck_answers_client_revision_nonnegative"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    attempt_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("examination_attempts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    examination_question_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("examination_questions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    answer_json: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    marked_for_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    client_revision: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    saved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )


class GradeRecord(Base):
    __tablename__ = "grading_records"
    __table_args__ = (
        CheckConstraint("marks_awarded >= 0", name="ck_grading_marks_nonnegative"),
        CheckConstraint(
            "max_marks > 0 AND marks_awarded <= max_marks", name="ck_grading_marks_maximum"
        ),
        CheckConstraint("grade_type IN ('automatic','manual')", name="ck_grading_type"),
        CheckConstraint("revision > 0", name="ck_grading_revision_positive"),
        UniqueConstraint("answer_id", "revision", name="uq_grading_answer_revision"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    answer_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("student_answers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    grader_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    grade_type: Mapped[str] = mapped_column(String(16), nullable=False)
    marks_awarded: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    max_marks: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    feedback: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    graded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExaminationResult(Base):
    __tablename__ = "examination_results"
    __table_args__ = (
        UniqueConstraint("attempt_id", name="uq_exam_results_attempt"),
        CheckConstraint(
            "grading_status IN ('pending_manual','complete')", name="ck_exam_results_grading_status"
        ),
        CheckConstraint(
            "publication_status IN ('pending_publication','published')",
            name="ck_exam_results_publication_status",
        ),
        CheckConstraint(
            "marks_obtained >= 0 AND marks_obtained <= total_marks", name="ck_exam_results_marks"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    attempt_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("examination_attempts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    examination_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("examinations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    student_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    total_marks: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    marks_obtained: Mapped[float] = mapped_column(
        Numeric(10, 2), nullable=False, default=0, server_default="0"
    )
    percentage: Mapped[float | None] = mapped_column(Numeric(7, 3), nullable=True)
    passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    grading_status: Mapped[str] = mapped_column(String(24), nullable=False, default="complete")
    publication_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending_publication"
    )
    feedback: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    published_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


Index(
    "ix_exam_assignments_student_status",
    ExaminationAssignment.student_id,
    ExaminationAssignment.status,
)
Index("ix_exam_attempts_exam_status", ExaminationAttempt.examination_id, ExaminationAttempt.status)
Index(
    "ix_exam_results_publication",
    ExaminationResult.publication_status,
    ExaminationResult.updated_at,
)

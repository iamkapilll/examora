"""Validated Phase 4 requests and safe student-facing response shapes."""

import json
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.examination import Difficulty, QuestionType


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExaminationCreate(StrictModel):
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(default="", max_length=8000)
    subject: str = Field(min_length=1, max_length=120)
    instructions: str = Field(default="", max_length=12000)
    duration_minutes: int = Field(ge=1, le=240)
    total_marks: float = Field(gt=0, le=100000)
    passing_marks: float = Field(ge=0, le=100000)
    starts_at: datetime
    ends_at: datetime
    max_attempts: int = Field(default=1, ge=1, le=10)
    randomize_questions: bool = False
    randomize_options: bool = False
    require_proctoring: bool = False
    require_microphone: bool = False
    require_fullscreen: bool = False
    answer_release_at: datetime | None = None

    @field_validator("starts_at", "ends_at", "answer_release_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("Schedule values must include a timezone.")
        return value

    @model_validator(mode="after")
    def validate_schedule_and_marks(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("The examination end must be after its start.")
        if self.passing_marks > self.total_marks:
            raise ValueError("Passing marks cannot exceed total marks.")
        if self.require_microphone and not self.require_proctoring:
            raise ValueError("Microphone monitoring requires proctoring to be enabled.")
        if self.require_fullscreen and not self.require_proctoring:
            raise ValueError("Fullscreen monitoring requires proctoring to be enabled.")
        return self


class ExaminationUpdate(StrictModel):
    title: str | None = Field(default=None, min_length=3, max_length=180)
    description: str | None = Field(default=None, max_length=8000)
    subject: str | None = Field(default=None, min_length=1, max_length=120)
    instructions: str | None = Field(default=None, max_length=12000)
    duration_minutes: int | None = Field(default=None, ge=1, le=240)
    total_marks: float | None = Field(default=None, gt=0, le=100000)
    passing_marks: float | None = Field(default=None, ge=0, le=100000)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    max_attempts: int | None = Field(default=None, ge=1, le=10)
    randomize_questions: bool | None = None
    randomize_options: bool | None = None
    require_proctoring: bool | None = None
    require_microphone: bool | None = None
    require_fullscreen: bool | None = None
    answer_release_at: datetime | None = None

    @field_validator("starts_at", "ends_at", "answer_release_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("Schedule values must include a timezone.")
        return value


class QuestionBankCreate(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    subject: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)


class QuestionOptionInput(StrictModel):
    text: str = Field(min_length=1, max_length=1200)
    is_correct: bool = False


class QuestionCreate(StrictModel):
    question_type: QuestionType
    question_text: str = Field(min_length=1, max_length=12000)
    subject: str = Field(min_length=1, max_length=120)
    difficulty: Difficulty = Difficulty.MEDIUM
    marks: float = Field(gt=0, le=10000)
    explanation: str = Field(default="", max_length=4000)
    options: list[QuestionOptionInput] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def validate_answer_options(self):
        option_count = len(self.options)
        correct_count = sum(option.is_correct for option in self.options)
        if self.question_type == QuestionType.SINGLE_CHOICE:
            if not 2 <= option_count <= 8 or correct_count != 1:
                raise ValueError(
                    "Single-answer questions need 2–8 options and exactly one correct answer."
                )
        elif self.question_type == QuestionType.MULTIPLE_CHOICE:
            if not 2 <= option_count <= 8 or correct_count < 1:
                raise ValueError(
                    "Multiple-answer questions need 2–8 options and at least one correct answer."
                )
        elif self.question_type == QuestionType.TRUE_FALSE:
            normalized = {option.text.strip().casefold() for option in self.options}
            if option_count != 2 or normalized != {"true", "false"} or correct_count != 1:
                raise ValueError(
                    "True/false questions need True and False options with one correct answer."
                )
        elif option_count:
            raise ValueError("Written questions cannot contain answer options.")
        return self


class QuestionPatch(StrictModel):
    question_type: QuestionType | None = None
    question_text: str | None = Field(default=None, min_length=1, max_length=12000)
    subject: str | None = Field(default=None, min_length=1, max_length=120)
    difficulty: Difficulty | None = None
    marks: float | None = Field(default=None, gt=0, le=10000)
    explanation: str | None = Field(default=None, max_length=4000)
    options: list[QuestionOptionInput] | None = Field(default=None, max_length=8)


class ExamQuestionSelection(StrictModel):
    question_id: UUID
    marks: float | None = Field(default=None, gt=0, le=10000)


class ReplaceExamQuestions(StrictModel):
    questions: list[ExamQuestionSelection] = Field(min_length=1, max_length=200)


class BulkAssignmentRequest(StrictModel):
    student_ids: list[UUID] = Field(min_length=1, max_length=500)

    @field_validator("student_ids")
    @classmethod
    def unique_students(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Student IDs must be unique.")
        return value


class AttemptStartRequest(StrictModel):
    proctoring_ready: bool = False


class AnswerSaveRequest(StrictModel):
    answer: Any = None
    marked_for_review: bool = False
    client_revision: int = Field(default=0, ge=0, le=2_000_000_000)

    @field_validator("answer")
    @classmethod
    def bound_answer_size(cls, value: Any) -> Any:
        if len(json.dumps(value, ensure_ascii=False, default=str)) > 12000:
            raise ValueError("An answer must be at most 12 KB.")
        return value


class ManualGradeItem(StrictModel):
    answer_id: UUID
    marks_awarded: float = Field(ge=0, le=10000)
    feedback: str = Field(default="", max_length=4000)


class ManualGradingRequest(StrictModel):
    grades: list[ManualGradeItem] = Field(min_length=1, max_length=200)


class ResultPublishRequest(StrictModel):
    feedback: str = Field(default="", max_length=4000)


class StudentOptionView(BaseModel):
    id: UUID
    text: str


class StudentQuestionView(BaseModel):
    examination_question_id: UUID
    question_type: QuestionType
    question_text: str
    subject: str
    difficulty: Difficulty
    marks: float
    options: list[StudentOptionView]


class StudentAnswerView(BaseModel):
    examination_question_id: UUID
    answer: Any = None
    marked_for_review: bool
    client_revision: int
    saved_at: datetime | None = None


class StudentExamListItem(BaseModel):
    id: UUID
    title: str
    subject: str
    description: str
    duration_minutes: int
    total_marks: float
    passing_marks: float
    starts_at: datetime
    ends_at: datetime
    status: str
    attempts_used: int
    attempts_remaining: int
    can_start: bool
    availability_reason: str | None = None
    latest_attempt_status: str | None = None


class StudentExamListResponse(BaseModel):
    examinations: list[StudentExamListItem]
    total: int


class AttemptResponse(BaseModel):
    id: UUID
    examination_id: UUID
    examination_title: str
    status: str
    attempt_number: int
    started_at: datetime
    expires_at: datetime
    submitted_at: datetime | None
    server_time: datetime
    total_marks: float
    passing_marks: float
    require_proctoring: bool
    require_microphone: bool
    require_fullscreen: bool
    proctoring_session_id: UUID | None
    questions: list[StudentQuestionView]
    answers: list[StudentAnswerView]


class AdminStudentView(BaseModel):
    id: UUID
    full_name: str
    email: str
    is_active: bool
    assigned: bool = False
    assignment_status: str | None = None
    latest_attempt_status: str | None = None


class AdminStudentListResponse(BaseModel):
    students: list[AdminStudentView]
    total: int


class ManualGradeQueueResponse(BaseModel):
    attempts: list[dict[str, Any]]
    total: int


class StudentResultListResponse(BaseModel):
    results: list[dict[str, Any]]
    total: int

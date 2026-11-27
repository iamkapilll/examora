"""Create the Phase 4 examination, attempt, and grading schema."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_examination_platform"
down_revision: str | None = "0003_create_proctoring"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "question_banks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("subject", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("length(trim(name)) > 0", name="ck_question_banks_name_nonempty"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("created_by", "name", name="uq_question_banks_owner_name"),
    )
    op.create_index("ix_question_banks_created_by", "question_banks", ["created_by"])
    op.create_index("ix_question_banks_subject", "question_banks", ["subject"])

    op.create_table(
        "questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("bank_id", sa.Uuid(), nullable=False),
        sa.Column("question_type", sa.String(32), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("subject", sa.String(120), nullable=False),
        sa.Column("difficulty", sa.String(16), server_default="medium", nullable=False),
        sa.Column("marks", sa.Numeric(10, 2), nullable=False),
        sa.Column("explanation", sa.Text(), server_default="", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "question_type IN ("
            "'single_choice','multiple_choice','true_false','short_answer','long_answer')",
            name="ck_questions_type",
        ),
        sa.CheckConstraint(
            "difficulty IN ('easy','medium','hard')", name="ck_questions_difficulty"
        ),
        sa.CheckConstraint("marks > 0", name="ck_questions_marks_positive"),
        sa.CheckConstraint("length(trim(question_text)) > 0", name="ck_questions_text_nonempty"),
        sa.ForeignKeyConstraint(["bank_id"], ["question_banks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("bank_id", "question_type", "subject", "difficulty"):
        op.create_index(f"ix_questions_{column}", "questions", [column])

    op.create_table(
        "question_options",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("option_text", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_correct", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("position >= 0", name="ck_question_options_position_nonnegative"),
        sa.CheckConstraint(
            "length(trim(option_text)) > 0", name="ck_question_options_text_nonempty"
        ),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("question_id", "position", name="uq_question_options_position"),
    )
    op.create_index("ix_question_options_question_id", "question_options", ["question_id"])

    op.create_table(
        "examinations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("subject", sa.String(120), nullable=False),
        sa.Column("instructions", sa.Text(), server_default="", nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("total_marks", sa.Numeric(10, 2), nullable=False),
        sa.Column("passing_marks", sa.Numeric(10, 2), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), server_default="draft", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "randomize_questions", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "randomize_options", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "require_proctoring", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "require_microphone", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "require_fullscreen", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("answer_release_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('draft','published','active','completed','archived')",
            name="ck_examinations_status",
        ),
        sa.CheckConstraint("duration_minutes BETWEEN 1 AND 240", name="ck_examinations_duration"),
        sa.CheckConstraint("total_marks > 0", name="ck_examinations_total_marks_positive"),
        sa.CheckConstraint(
            "passing_marks >= 0 AND passing_marks <= total_marks",
            name="ck_examinations_passing_marks",
        ),
        sa.CheckConstraint("max_attempts BETWEEN 1 AND 10", name="ck_examinations_attempt_limit"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_examinations_schedule"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("created_by", "subject", "starts_at", "ends_at", "status"):
        op.create_index(f"ix_examinations_{column}", "examinations", [column])

    op.create_table(
        "examination_questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("examination_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("marks", sa.Numeric(10, 2), nullable=False),
        sa.Column("question_snapshot", sa.JSON(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("position >= 0", name="ck_exam_questions_position_nonnegative"),
        sa.CheckConstraint("marks > 0", name="ck_exam_questions_marks_positive"),
        sa.ForeignKeyConstraint(["examination_id"], ["examinations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("examination_id", "position", name="uq_exam_questions_position"),
        sa.UniqueConstraint("examination_id", "question_id", name="uq_exam_questions_question"),
    )
    op.create_index(
        "ix_examination_questions_examination_id", "examination_questions", ["examination_id"]
    )
    op.create_index(
        "ix_examination_questions_question_id", "examination_questions", ["question_id"]
    )

    op.create_table(
        "examination_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("examination_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(16), server_default="assigned", nullable=False),
        sa.Column(
            "assigned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('assigned','revoked')", name="ck_exam_assignments_status"),
        sa.ForeignKeyConstraint(["examination_id"], ["examinations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("examination_id", "student_id", name="uq_exam_assignments_student"),
    )
    for column in ("examination_id", "student_id", "status"):
        op.create_index(f"ix_examination_assignments_{column}", "examination_assignments", [column])
    op.create_index(
        "ix_exam_assignments_student_status", "examination_assignments", ["student_id", "status"]
    )

    op.create_table(
        "examination_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("examination_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), server_default="in_progress", nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("question_order", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("option_order", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("attempt_number > 0", name="ck_exam_attempt_number_positive"),
        sa.CheckConstraint(
            "status IN ('in_progress','submitted','expired')", name="ck_exam_attempt_status"
        ),
        sa.CheckConstraint("expires_at > started_at", name="ck_exam_attempt_deadline"),
        sa.ForeignKeyConstraint(
            ["assignment_id"], ["examination_assignments.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["examination_id"], ["examinations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "examination_id", "student_id", "attempt_number", name="uq_exam_attempt_number"
        ),
    )
    for column in ("assignment_id", "examination_id", "student_id", "status", "expires_at"):
        op.create_index(f"ix_examination_attempts_{column}", "examination_attempts", [column])
    op.create_index(
        "uq_exam_attempt_active_student",
        "examination_attempts",
        ["examination_id", "student_id"],
        unique=True,
        postgresql_where=sa.text("status = 'in_progress'"),
        sqlite_where=sa.text("status = 'in_progress'"),
    )
    op.create_index(
        "ix_exam_attempts_exam_status", "examination_attempts", ["examination_id", "status"]
    )

    op.create_table(
        "student_answers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("examination_question_id", sa.Uuid(), nullable=False),
        sa.Column("answer_json", sa.JSON(), nullable=True),
        sa.Column(
            "marked_for_review", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("client_revision", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "saved_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("client_revision >= 0", name="ck_answers_client_revision_nonnegative"),
        sa.ForeignKeyConstraint(["attempt_id"], ["examination_attempts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["examination_question_id"], ["examination_questions.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "attempt_id", "examination_question_id", name="uq_answers_attempt_question"
        ),
    )
    for column in ("attempt_id", "examination_question_id", "saved_at"):
        op.create_index(f"ix_student_answers_{column}", "student_answers", [column])

    op.create_table(
        "grading_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("answer_id", sa.Uuid(), nullable=False),
        sa.Column("grader_id", sa.Uuid(), nullable=True),
        sa.Column("grade_type", sa.String(16), nullable=False),
        sa.Column("marks_awarded", sa.Numeric(10, 2), nullable=False),
        sa.Column("max_marks", sa.Numeric(10, 2), nullable=False),
        sa.Column("feedback", sa.Text(), server_default="", nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column(
            "graded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("marks_awarded >= 0", name="ck_grading_marks_nonnegative"),
        sa.CheckConstraint(
            "max_marks > 0 AND marks_awarded <= max_marks", name="ck_grading_marks_maximum"
        ),
        sa.CheckConstraint("grade_type IN ('automatic','manual')", name="ck_grading_type"),
        sa.CheckConstraint("revision > 0", name="ck_grading_revision_positive"),
        sa.ForeignKeyConstraint(["answer_id"], ["student_answers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["grader_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("answer_id", "revision", name="uq_grading_answer_revision"),
    )
    op.create_index("ix_grading_records_answer_id", "grading_records", ["answer_id"])
    op.create_index("ix_grading_records_grader_id", "grading_records", ["grader_id"])

    op.create_table(
        "examination_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("examination_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("total_marks", sa.Numeric(10, 2), nullable=False),
        sa.Column("marks_obtained", sa.Numeric(10, 2), server_default="0", nullable=False),
        sa.Column("percentage", sa.Numeric(7, 3), nullable=True),
        sa.Column("passed", sa.Boolean(), nullable=True),
        sa.Column("grading_status", sa.String(24), server_default="complete", nullable=False),
        sa.Column(
            "publication_status",
            sa.String(24),
            server_default="pending_publication",
            nullable=False,
        ),
        sa.Column("feedback", sa.Text(), server_default="", nullable=False),
        sa.Column("published_by", sa.Uuid(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "grading_status IN ('pending_manual','complete')", name="ck_exam_results_grading_status"
        ),
        sa.CheckConstraint(
            "publication_status IN ('pending_publication','published')",
            name="ck_exam_results_publication_status",
        ),
        sa.CheckConstraint(
            "marks_obtained >= 0 AND marks_obtained <= total_marks", name="ck_exam_results_marks"
        ),
        sa.ForeignKeyConstraint(["attempt_id"], ["examination_attempts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["examination_id"], ["examinations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["published_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("attempt_id", name="uq_exam_results_attempt"),
    )
    for column in ("attempt_id", "examination_id", "student_id"):
        op.create_index(f"ix_examination_results_{column}", "examination_results", [column])
    op.create_index(
        "ix_exam_results_publication",
        "examination_results",
        ["publication_status", "updated_at"],
    )

    with op.batch_alter_table("proctoring_sessions") as batch_op:
        batch_op.add_column(sa.Column("exam_attempt_id", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key(
            "fk_proctoring_sessions_exam_attempt_id_examination_attempts",
            "examination_attempts",
            ["exam_attempt_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_proctoring_sessions_exam_attempt_id", ["exam_attempt_id"])


def downgrade() -> None:
    with op.batch_alter_table("proctoring_sessions") as batch_op:
        batch_op.drop_index("ix_proctoring_sessions_exam_attempt_id")
        batch_op.drop_constraint(
            "fk_proctoring_sessions_exam_attempt_id_examination_attempts", type_="foreignkey"
        )
        batch_op.drop_column("exam_attempt_id")

    op.drop_index("ix_exam_results_publication", table_name="examination_results")
    for column in ("student_id", "examination_id", "attempt_id"):
        op.drop_index(f"ix_examination_results_{column}", table_name="examination_results")
    op.drop_table("examination_results")
    op.drop_index("ix_grading_records_grader_id", table_name="grading_records")
    op.drop_index("ix_grading_records_answer_id", table_name="grading_records")
    op.drop_table("grading_records")
    for column in ("saved_at", "examination_question_id", "attempt_id"):
        op.drop_index(f"ix_student_answers_{column}", table_name="student_answers")
    op.drop_table("student_answers")
    op.drop_index("uq_exam_attempt_active_student", table_name="examination_attempts")
    op.drop_index("ix_exam_attempts_exam_status", table_name="examination_attempts")
    for column in ("expires_at", "status", "student_id", "examination_id", "assignment_id"):
        op.drop_index(f"ix_examination_attempts_{column}", table_name="examination_attempts")
    op.drop_table("examination_attempts")
    op.drop_index("ix_exam_assignments_student_status", table_name="examination_assignments")
    for column in ("status", "student_id", "examination_id"):
        op.drop_index(f"ix_examination_assignments_{column}", table_name="examination_assignments")
    op.drop_table("examination_assignments")
    op.drop_index("ix_examination_questions_question_id", table_name="examination_questions")
    op.drop_index("ix_examination_questions_examination_id", table_name="examination_questions")
    op.drop_table("examination_questions")
    for column in ("status", "ends_at", "starts_at", "subject", "created_by"):
        op.drop_index(f"ix_examinations_{column}", table_name="examinations")
    op.drop_table("examinations")
    op.drop_index("ix_question_options_question_id", table_name="question_options")
    op.drop_table("question_options")
    for column in ("difficulty", "subject", "question_type", "bank_id"):
        op.drop_index(f"ix_questions_{column}", table_name="questions")
    op.drop_table("questions")
    op.drop_index("ix_question_banks_subject", table_name="question_banks")
    op.drop_index("ix_question_banks_created_by", table_name="question_banks")
    op.drop_table("question_banks")

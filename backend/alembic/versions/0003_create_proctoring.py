"""Create consent, enrollment, session, and review-event tables."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0003_create_proctoring"
down_revision = "0002_create_ml_models"
branch_labels = None
depends_on = None


enrollment_status = postgresql.ENUM(
    "active", "revoked", name="enrollmentstatus", create_type=False
)
session_status = postgresql.ENUM(
    "active",
    "completed",
    "terminated",
    "expired",
    name="proctoringsessionstatus",
    create_type=False,
)
severity = postgresql.ENUM(
    "info", "low", "medium", "high", name="proctoringseverity", create_type=False
)
review_status = postgresql.ENUM(
    "pending",
    "in_review",
    "reviewed",
    "dismissed",
    name="proctoringreviewstatus",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    enrollment_status.create(bind, checkfirst=True)
    session_status.create(bind, checkfirst=True)
    severity.create(bind, checkfirst=True)
    review_status.create(bind, checkfirst=True)

    op.create_table(
        "biometric_consents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("policy_version", sa.String(length=32), nullable=False),
        sa.Column("purpose", sa.String(length=255), nullable=False),
        sa.Column("is_granted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_biometric_consents_user_id", "biometric_consents", ["user_id"], unique=True)

    op.create_table(
        "face_enrollments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("consent_id", sa.Uuid(), nullable=True),
        sa.Column(
            "status", enrollment_status, server_default="active", nullable=False
        ),
        sa.Column("embedding_backend", sa.String(length=32), nullable=False),
        sa.Column("embedding_model", sa.String(length=120), nullable=False),
        sa.Column("embedding_version", sa.String(length=40), nullable=False),
        sa.Column("embedding_dimension", sa.Integer(), nullable=False),
        sa.Column("sample_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("quality_score", sa.Float(), server_default="0", nullable=False),
        sa.Column("template_ciphertext", sa.Text(), nullable=False),
        sa.Column("template_sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "enrolled_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("details", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["consent_id"], ["biometric_consents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_face_enrollments_user_id", "face_enrollments", ["user_id"], unique=True)

    op.create_table(
        "proctoring_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("enrollment_id", sa.Uuid(), nullable=True),
        sa.Column("status", session_status, server_default="active", nullable=False),
        sa.Column(
            "label", sa.String(length=120), server_default="Proctoring session", nullable=False
        ),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("frame_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("event_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("termination_reason", sa.String(length=255), nullable=True),
        sa.Column("details", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["enrollment_id"], ["face_enrollments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_proctoring_sessions_user_id", "proctoring_sessions", ["user_id"])
    op.create_index(
        "uq_proctoring_sessions_user_active",
        "proctoring_sessions",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "proctoring_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("severity", severity, server_default="info", nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column(
            "occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("review_status", review_status, server_default="pending", nullable=False),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dedupe_key", sa.String(length=255), nullable=True),
        sa.Column("details", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["session_id"], ["proctoring_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in (
        "session_id",
        "user_id",
        "event_type",
        "occurred_at",
        "review_status",
        "dedupe_key",
    ):
        op.create_index(f"ix_proctoring_events_{column}", "proctoring_events", [column])
    op.create_index(
        "ix_proctoring_events_session_occurred",
        "proctoring_events",
        ["session_id", "occurred_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_proctoring_events_session_occurred", table_name="proctoring_events")
    for column in (
        "dedupe_key",
        "review_status",
        "occurred_at",
        "event_type",
        "user_id",
        "session_id",
    ):
        op.drop_index(f"ix_proctoring_events_{column}", table_name="proctoring_events")
    op.drop_table("proctoring_events")
    op.drop_index("uq_proctoring_sessions_user_active", table_name="proctoring_sessions")
    op.drop_index("ix_proctoring_sessions_user_id", table_name="proctoring_sessions")
    op.drop_table("proctoring_sessions")
    op.drop_index("ix_face_enrollments_user_id", table_name="face_enrollments")
    op.drop_table("face_enrollments")
    op.drop_index("ix_biometric_consents_user_id", table_name="biometric_consents")
    op.drop_table("biometric_consents")
    bind = op.get_bind()
    review_status.drop(bind, checkfirst=True)
    severity.drop(bind, checkfirst=True)
    session_status.drop(bind, checkfirst=True)
    enrollment_status.drop(bind, checkfirst=True)

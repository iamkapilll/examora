"""PostgreSQL metadata for trained Phase 2 model artifacts.

The artifact itself (a Joblib file) stays in the ignored local artifact
directory. This table stores provenance, hashes, metrics, and evaluation output
so the admin dashboard can list models without loading any pickle file.
"""

from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MLModelStatus(str, Enum):
    TRAINED = "trained"
    EVALUATED = "evaluated"
    ARCHIVED = "archived"
    FAILED = "failed"


class MLModel(Base):
    __tablename__ = "ml_models"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_ml_models_name_version"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[MLModelStatus] = mapped_column(
        SqlEnum(
            MLModelStatus,
            name="mlmodelstatus",
            values_callable=lambda statuses: [status.value for status in statuses],
        ),
        nullable=False,
        default=MLModelStatus.TRAINED,
    )

    artifact_path: Mapped[str] = mapped_column(String(512), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)

    embedding_backend: Mapped[str] = mapped_column(String(32), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(120), nullable=False)
    embedding_dimension: Mapped[int] = mapped_column(Integer, nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")

    training_sample_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    feature_dimension: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hyperparameters: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    metrics: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    evaluation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    training_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
